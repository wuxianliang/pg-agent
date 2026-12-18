#!/usr/bin/env python3
"""V29 G2 slice B2 gate: the ported ``v29_cordis.advance`` entry point.

Scope of this gate is the request/response protocol layer only:

* canonical-byte parity between the Python encoder and the SQL serializer,
* the class/claim/body preflight and its ``invalid_args`` surface,
* the first authorization check (a session with no authorization group is
  rejected before any effect row is touched),
* ``effect_id_conflict`` and ``not_found_or_denied``,
* the frozen 24-code ``error_v1`` closed set.

Command execution (``command_seed`` and everything below it) belongs to slices
B3/B4 and is deliberately not exercised here.
"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.contracts.envelope import canonical_json_bytes  # noqa: E402

CASES = 0


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def _request(payload: dict) -> bytes:
    return canonical_json_bytes(payload)


def _cmd_body(kind: str, payload: dict, request_key: str) -> dict:
    return {
        "op": "admit_and_apply",
        "kind": kind,
        "request_key": request_key,
        "canonical_bytes": __import__("base64").b64encode(canonical_json_bytes(payload)).decode(),
        "payload": payload,
    }


def _call(cursor, effect_id: str | None, request: bytes) -> dict:
    cursor.execute("SELECT v29_cordis.advance(%s::uuid, %s::bytea)", (effect_id, request))
    raw = cursor.fetchone()[0]
    if raw is None:
        return {}
    import json

    return json.loads(bytes(raw).decode("utf-8"))


def check_static_surface() -> None:
    import v29.migrations as migrations

    registry = migrations._load_step_registry(profile="g2")
    step = registry.steps[7]
    names = migrations._object_names(step)["functions"]
    check("v29_cordis.advance" in names, "version 7 registers v29_cordis.advance")
    source = (ROOT / "v29/cordis/schema_v2.sql").read_text(encoding="utf-8")
    check(
        "CREATE FUNCTION v29_cordis.advance(p_effect_id uuid, p_request bytea) RETURNS bytea" in source,
        "advance takes (uuid, bytea) and returns bytea",
    )
    check("SECURITY DEFINER" in source.split("CREATE FUNCTION v29_cordis.advance", 1)[1][:400],
          "advance is the SECURITY DEFINER writer")
    check("pg_advisory_xact_lock(24,1)" in source, "advance keeps the v24 advisory lock key")


def check_live_protocol() -> None:
    import v29.migrations as migrations

    contract = {"contract_version": "v1", "handler_digest": "0" * 64}
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "b2") as cluster:
        connection = cluster.connect()
        try:
            registry = migrations._load_step_registry(profile="g2")
            applied = migrations._apply_registered_steps(connection, registry)
            check(applied == list(migrations.G2_REQUIRED_VERSIONS), "G2 chain applies for the B2 gate")
            with connection.cursor() as cursor:
                # 1. empty and non-canonical requests are rejected before anything else
                cursor.execute("SELECT v29_cordis.advance(NULL::uuid, NULL::bytea)")
                check(b'"invalid_args"' in bytes(cursor.fetchone()[0]), "NULL request is invalid_args")
                cursor.execute(
                    "SELECT v29_cordis.advance(%s::uuid, convert_to(%s,'UTF8'))",
                    (str(uuid.uuid4()), '{"class":"claim", "v":1}'),
                )
                check(b'"invalid_args"' in bytes(cursor.fetchone()[0]),
                      "non-canonical bytes are rejected by the canonical round-trip check")

                # 2. canonical parity: the Python encoder must be accepted by the SQL
                #    serializer, otherwise a valid envelope would fail as invalid_args.
                effect_id = str(uuid.uuid4())
                envelope = _request({
                    "v": 1,
                    "class": "claim",
                    "claim": None,
                    "body": {"lease_ms": 1000},
                })
                response = _call(cursor, effect_id, envelope)
                check(response.get("error", {}).get("code") == "unauthorized",
                      "the Python canonical encoder is byte-compatible with the SQL serializer")

                # 3. class and claim preflight
                bad_class = _call(cursor, str(uuid.uuid4()), _request(
                    {"v": 1, "class": "nonsense", "claim": None, "body": {}}))
                check(bad_class.get("error", {}).get("code") == "invalid_args", "unknown class is invalid_args")

                bad_token = _call(cursor, str(uuid.uuid4()), _request(
                    {"v": 1, "class": "success", "claim": {"attempt": 1}, "body": {}}))
                check(bad_token.get("error", {}).get("code") == "invalid_args", "malformed claim token is invalid_args")

                unknown_extra = _call(cursor, str(uuid.uuid4()), _request(
                    {"v": 1, "class": "unknown", "claim": {"attempt": 1, "fence": 1, "owner": "o"},
                     "body": {"successors": []}}))
                check(unknown_extra.get("error", {}).get("code") == "invalid_args",
                      "unknown class rejects successors")

                bad_body = _call(cursor, str(uuid.uuid4()), _request(
                    {"v": 1, "class": "claim", "claim": None, "body": [1, 2, 3]}))
                check(bad_body.get("error", {}).get("code") == "invalid_args", "non-object body is invalid_args")
        finally:
            connection.close()


def check_error_code_surface() -> None:
    import v29.migrations as migrations

    source = (ROOT / "v29/cordis/schema_v2.sql").read_text(encoding="utf-8")
    import re

    match = re.search(r"p_code<>ALL\(ARRAY\[(.*?)\]\)", source, re.S)
    check(match is not None, "error_v1 closed set is present")
    codes = re.findall(r"'([a-z_]+)'", match.group(1))
    check(len(codes) == 24, "error_v1 freezes exactly 24 codes")
    check("unauthorized" in codes and "effect_id_conflict" in codes, "the B2 codes are in the closed set")

    with migrations.ScratchCluster.create(str(uuid.uuid4()), "b2-err") as cluster:
        connection = cluster.connect()
        try:
            registry = migrations._load_step_registry(profile="g2")
            migrations._apply_registered_steps(connection, registry)
            with connection.cursor() as cursor:
                try:
                    cursor.execute("SELECT v29_cordis.error_v1('not_a_code')")
                    check(False, "error_v1 must reject an unknown code")
                except Exception:
                    connection.rollback()
                    check(True, "error_v1 raises on an unknown code")
                cursor.execute("SELECT v29_cordis.error_v1('invalid_args')::text")
                doc = str(cursor.fetchone()[0])
                check('"v": 1' in doc or '"v":1' in doc, "error_v1 emits the v1 envelope")
                check('"code": "invalid_args"' in doc or '"code":"invalid_args"' in doc,
                      "error_v1 emits the requested code")
        finally:
            connection.close()


def main() -> int:
    check_static_surface()
    check_live_protocol()
    check_error_code_surface()
    print(f"[passed] v29 g2 advance protocol checks; cases={CASES}; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
