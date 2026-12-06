"""Deterministic Lane B fixture catalog access and scratch identity helpers.

The catalog JSON is machine-readable input description only.  Rows derived from
it are fixture-injected control-plane seeds; they are not runtime lifecycle
writes.  Hash formulas intentionally delegate to Lane A's public Python helper
surface so Lane B does not reimplement the scratch canonicalization rules.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any, Iterable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v26.w5.lane_a.control import canonical_domain_digest, canonical_target_keys, inverse_identity  # noqa: E402

W5_DIR = Path(__file__).resolve().parents[1]
CATALOG_PATH = W5_DIR / "fixtures" / "catalog.json"
CATALOG_SCHEMA_VERSION = "w5-lane-b-fixture-catalog-v1"
FIXTURE_INPUT_BOUNDARY = (
    "fixture_injected seed rows are deterministic inputs only; they are not runtime lifecycle writes"
)
RUNTIME_USAGE_BOUNDARY = (
    "runtime evidence must be produced by committed w5ep_*/w5cs_* control transactions "
    "or approved w5read_* calls; fixture rows alone prove only input construction"
)


class FixtureCatalogError(ValueError):
    pass


def load_fixture_catalog(path: Path = CATALOG_PATH) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise FixtureCatalogError(f"cannot load Lane B fixture catalog {path}: {type(exc).__name__}: {exc}") from exc
    if not isinstance(value, dict):
        raise FixtureCatalogError("fixture catalog top-level value is not an object")
    if value.get("schema_version") != CATALOG_SCHEMA_VERSION:
        raise FixtureCatalogError(f"fixture catalog schema_version is not {CATALOG_SCHEMA_VERSION}")
    entries = value.get("entries")
    if not isinstance(entries, list) or not entries:
        raise FixtureCatalogError("fixture catalog entries must be a nonempty list")
    seen: set[str] = set()
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise FixtureCatalogError(f"fixture catalog entry {index} is not an object")
        fixture_id = entry.get("fixture_id")
        if not isinstance(fixture_id, str) or not fixture_id:
            raise FixtureCatalogError(f"fixture catalog entry {index} has no fixture_id")
        if fixture_id in seen:
            raise FixtureCatalogError(f"duplicate fixture_id {fixture_id}")
        seen.add(fixture_id)
        if entry.get("evidence_origin") != "fixture_injected":
            raise FixtureCatalogError(f"{fixture_id}: evidence_origin must be fixture_injected")
        if not isinstance(entry.get("runtime_usage_boundary"), str) or not entry["runtime_usage_boundary"]:
            raise FixtureCatalogError(f"{fixture_id}: missing runtime usage boundary")
        if entry.get("not_runtime_lifecycle_write") is not True:
            raise FixtureCatalogError(f"{fixture_id}: must explicitly mark not_runtime_lifecycle_write=true")
    return value


def catalog_entry(fixture_id: str, *, catalog: Mapping[str, Any] | None = None) -> dict[str, Any]:
    document = dict(catalog or load_fixture_catalog())
    for entry in document.get("entries", []):
        if entry.get("fixture_id") == fixture_id:
            return dict(entry)
    raise FixtureCatalogError(f"fixture catalog has no entry {fixture_id!r}")


def catalog_entry_ids(kind: str | None = None, *, catalog: Mapping[str, Any] | None = None) -> tuple[str, ...]:
    document = dict(catalog or load_fixture_catalog())
    ids: list[str] = []
    for entry in document.get("entries", []):
        if kind is None or entry.get("kind") == kind:
            ids.append(str(entry.get("fixture_id")))
    return tuple(ids)


def inverse_identity_payload(
    fiber: str,
    episode: str,
    seq: int,
    effect_id: str,
    effect_version: int,
    keys: Iterable[str],
) -> dict[str, Any]:
    """Return deterministic inverse identity using Lane A scratch formulas."""
    ordered = canonical_target_keys(keys)
    input_hash, descriptor_digest, observed_domain_digest = inverse_identity(
        fiber, episode, seq, effect_id, effect_version, ordered
    )
    return {
        "fiber_id": fiber,
        "episode_id": episode,
        "seq": seq,
        "effect_id": effect_id,
        "effect_version": effect_version,
        "target_keys": ordered,
        "input_hash": input_hash,
        "descriptor_digest": descriptor_digest,
        "observed_domain_digest": observed_domain_digest,
        "identity_formula_source": "v26.w5.lane_a.control.inverse_identity",
    }


def abc_base_entry() -> dict[str, Any]:
    return catalog_entry("abc-three-generation-base")


def abc_generation_identity(generation: str) -> dict[str, Any]:
    """Compute one deterministic A/B/C generation inverse identity."""
    entry = abc_base_entry()
    seed = entry["identity_seed"]
    try:
        gen = seed["episodes"][generation]
    except KeyError as exc:
        raise FixtureCatalogError(f"unknown A/B/C generation {generation!r}") from exc
    payload = inverse_identity_payload(
        seed["fiber"],
        gen["episode"],
        int(gen["inverse_seq"]),
        gen["effect_id"],
        int(gen["effect_version"]),
        [seed["stable_key"]],
    )
    payload.update(
        {
            "generation": generation,
            "stable_key": seed["stable_key"],
            "forward_payload": dict(gen["forward_payload"]),
            "restore_payload": dict(gen["restore_payload"]),
            "restore_owner_effect_id": gen["restore_owner_effect_id"],
            "restore_owner_effect_version": int(gen["restore_owner_effect_version"]),
            "restore_target_version": int(gen["restore_target_version"]),
            "evidence_origin": "fixture_injected",
            "runtime_usage_boundary": FIXTURE_INPUT_BOUNDARY,
        }
    )
    return payload


def abc_current_target() -> dict[str, Any]:
    seed = abc_base_entry()["identity_seed"]
    current = dict(seed["current_target"])
    current.update(
        {
            "target_key": seed["stable_key"],
            "fiber_id": seed["fiber"],
            "evidence_origin": "fixture_injected",
            "runtime_usage_boundary": FIXTURE_INPUT_BOUNDARY,
        }
    )
    return current


def compensation_identity_payload(stem: str, *, effect_version: int = 1) -> dict[str, Any]:
    """Return the deterministic identity shape used by Lane B compensation drivers."""
    fiber = f"F-w5b-{stem}"
    episode = f"epX-w5b-{stem}"
    key = f"K/w5b/{stem}"
    effect_id = f"eX-w5b-{stem}"
    payload = inverse_identity_payload(fiber, episode, 1, effect_id, effect_version, [key])
    payload.update(
        {
            "fixture_id": f"compensation-{stem}",
            "execution_id": f"exec-w5b-{stem}",
            "attempt": 1,
            "idempotency_key": f"idem-w5b-{stem}",
            "fencing_token": 1,
            "external_condition_id": f"cond-w5b-{stem}",
            "evidence_origin": "fixture_injected",
            "runtime_usage_boundary": FIXTURE_INPUT_BOUNDARY,
        }
    )
    return payload


def compact_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def catalog_facts() -> dict[str, Any]:
    """Small machine-readable catalog validation summary for tests/runners."""
    document = load_fixture_catalog()
    return {
        "schema_version": document["schema_version"],
        "entry_count": len(document["entries"]),
        "entry_ids": [entry["fixture_id"] for entry in document["entries"]],
        "kinds": sorted({str(entry.get("kind")) for entry in document["entries"]}),
        "identity_formulas": dict(document["identity_formulas"]),
        "evidence_origin_rules": dict(document["evidence_origin_rules"]),
    }
