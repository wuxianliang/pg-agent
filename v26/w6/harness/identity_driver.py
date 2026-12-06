"""Command-line driver for Lane D deterministic identity derivation/verification."""
from __future__ import annotations

import argparse
import json
import sys

from .common import ROOT, HarnessError, load_json, pretty_json_text
from .identity import IDENTITIES_PATH, derive_fixture_identities, validate_authoritative_input_hashes, verify_record_roundtrip, write_fixture_identities


def verify_identities() -> dict[str, object]:
    derived = derive_fixture_identities()
    on_disk = load_json(ROOT / IDENTITIES_PATH)
    if on_disk != derived["identities"]:
        raise HarnessError("on-disk identities.json differs from deterministic rederivation")
    rows = []
    fixtures = {row["fixture_id"]: row for row in derived["manifest"]["fixtures"]}
    for record in derived["identities"]["records"]:
        descriptor = load_json(ROOT / fixtures[record["fixture_id"]]["descriptor_path"])
        verify_record_roundtrip(record, descriptor)
        rows.append({"fixture_id": record["fixture_id"], "artifact_digest": record["artifact_digest"], "verified": True})
    return {"schema_version": "w6-identity-verify-result-v1", "verified_count": len(rows), "records": rows, **validate_authoritative_input_hashes()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lane D identity deriver/verifier (spike-only)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("derive", help="derive and write deterministic identities/manifest")
    sub.add_parser("verify", help="verify on-disk identities by deterministic roundtrip")
    args = parser.parse_args(argv)
    try:
        if args.command == "derive":
            result = write_fixture_identities()["write_result"]
        else:
            result = verify_identities()
    except Exception as exc:
        print(f"identity-driver error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
