"""Shared fail-closed child-process environment policy for v29 offline runners.

The policy is deliberately independent of database drivers and validation code so
migration execution, final harnesses, and evidence packaging use exactly the same
predicate.  Public proofs contain only states, counts, and digests; key names and
values are never copied into the proof.
"""
from __future__ import annotations

import hashlib
import json
import os
from typing import Mapping

POLICY_ID = "v29-offline-child-environment-policy-v1"
PYTHONDONTWRITEBYTECODE = "PYTHONDONTWRITEBYTECODE"

# Exact infrastructure keys needed by offline uv/python and the direct copied
# PostgreSQL executables.  Everything else is removed even when it is not in a
# explicitly forbidden sensitive class.
_ALLOWED_EXACT = frozenset({
    "PATH", "HOME", "TMPDIR", "TEMP", "TMP", "LANG", "LC_ALL", "LC_CTYPE",
    "TZ", "USER", "LOGNAME", "SHELL", "PYTHONDONTWRITEBYTECODE",
    "SYSTEMROOT", "COMSPEC", "__CF_USER_TEXT_ENCODING",
})
_ALLOWED_PREFIXES = ("LC_",)


def forbidden_environment_key_classes(key: str) -> tuple[str, ...]:
    """Return public-safe sensitive classes matched by an environment key name."""
    upper = key.upper()
    classes: list[str] = []
    if upper.startswith("PG"):
        classes.append("postgresql_connection")
    if "API" in upper:
        classes.append("api_material")
    if "TOKEN" in upper:
        classes.append("token_material")
    if "SECRET" in upper:
        classes.append("secret_material")
    if "PASSWORD" in upper or "PASSWD" in upper:
        classes.append("password_material")
    if "AUTH" in upper or "CREDENTIAL" in upper or "KEY" in upper:
        classes.append("auth_or_key_material")
    if "PROVIDER" in upper:
        classes.append("provider_material")
    if "DSN" in upper or "DATABASE_URL" in upper or "DB_URI" in upper or upper.endswith(("_URI", "_URL", "_HOST", "_PORT")):
        classes.append("connection_material")
    return tuple(classes)


def environment_key_allowed(key: str) -> bool:
    return key in _ALLOWED_EXACT or any(key.startswith(prefix) for prefix in _ALLOWED_PREFIXES)


def _canonical(data: object) -> bytes:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


POLICY_DESCRIPTION = {
    "policy_id": POLICY_ID,
    "allowed_exact": sorted(_ALLOWED_EXACT),
    "allowed_prefixes": list(_ALLOWED_PREFIXES),
    "forbidden_classes": [
        "postgresql_connection", "api_material", "token_material", "secret_material",
        "password_material", "auth_or_key_material", "provider_material", "connection_material",
    ],
    "required_overrides": {PYTHONDONTWRITEBYTECODE: "1"},
}
POLICY_DIGEST = _sha256(_canonical(POLICY_DESCRIPTION))
PROOF_DOMAIN = "v29.foundation-v2.environment-scrub-proof.v1"


class EnvironmentPolicyError(RuntimeError):
    pass


def scrub_environment_mapping(source: Mapping[str, str] | None = None) -> tuple[dict[str, str], dict[str, object]]:
    """Return a scrubbed child environment and a public-safe enforcement proof."""
    incoming = dict(os.environ if source is None else source)
    scrubbed: dict[str, str] = {}
    forbidden_counts: dict[str, int] = {}
    forbidden_survivors: dict[str, int] = {}
    removed_forbidden = 0
    removed_not_allowlisted = 0
    for key, value in incoming.items():
        forbidden = forbidden_environment_key_classes(key)
        if environment_key_allowed(key) and not forbidden:
            scrubbed[key] = value
            continue
        if forbidden:
            removed_forbidden += 1
            for cls in forbidden:
                forbidden_counts[cls] = forbidden_counts.get(cls, 0) + 1
        else:
            removed_not_allowlisted += 1
    scrubbed[PYTHONDONTWRITEBYTECODE] = "1"
    for key in scrubbed:
        for cls in forbidden_environment_key_classes(key):
            forbidden_survivors[cls] = forbidden_survivors.get(cls, 0) + 1
    proof = {
        "v": 1,
        "policy_id": POLICY_ID,
        "policy_digest": POLICY_DIGEST,
        "enforcement_state": "enforced" if not forbidden_survivors else "violated",
        "input_key_count": len(incoming),
        "retained_key_count": len(scrubbed),
        "removed_key_count": removed_forbidden + removed_not_allowlisted,
        "removed_forbidden_key_count": removed_forbidden,
        "removed_not_allowlisted_key_count": removed_not_allowlisted,
        "forbidden_class_counts": dict(sorted(forbidden_counts.items())),
        "forbidden_surviving_count": sum(forbidden_survivors.values()),
        "forbidden_surviving_class_counts": dict(sorted(forbidden_survivors.items())),
        "key_values_copied": False,
        "key_names_copied": False,
        "proof_digest_basis": "canonical_domain_without_key_names_or_values",
    }
    material = dict(proof)
    proof["proof_digest"] = _sha256(PROOF_DOMAIN.encode("ascii") + b"\x00" + _canonical(material))
    return scrubbed, proof


def assert_environment_scrubbed(env: Mapping[str, str]) -> None:
    survivors = {key: forbidden_environment_key_classes(key) for key in env if forbidden_environment_key_classes(key)}
    if survivors:
        raise EnvironmentPolicyError("forbidden environment key classes survive child-environment scrubbing")
    disallowed = [key for key in env if not environment_key_allowed(key)]
    if disallowed:
        raise EnvironmentPolicyError("non-allowlisted environment keys survive child-environment scrubbing")


def child_environment(source: Mapping[str, str] | None = None) -> tuple[dict[str, str], dict[str, object]]:
    env, proof = scrub_environment_mapping(source)
    assert_environment_scrubbed(env)
    return env, proof


def scrub_process_environment() -> dict[str, object]:
    """Scrub the current process environment in place before connections/children."""
    env, proof = child_environment(os.environ)
    os.environ.clear()
    os.environ.update(env)
    return proof
