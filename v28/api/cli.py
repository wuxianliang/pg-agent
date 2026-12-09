"""Thin typed V28 CLI adapter.

The CLI exposes only registered public verbs.  Authentication context and role
admission remain outside the payload; internal verbs are absent rather than
hidden behind flags.
"""
from __future__ import annotations

import argparse
import json
import sys

from v28.contracts import INTERNAL_VERBS, PUBLIC_VERBS, decode_public_request
from v28.control.ownership import AuthenticatedContext


class V28Cli:
    def __init__(self, service, *, subject: str, agent: str):
        self.service = service
        self.context = AuthenticatedContext(subject, agent)

    def execute(self, verb: str, payload: dict):
        if verb in INTERNAL_VERBS or verb not in PUBLIC_VERBS:
            raise ValueError("invalid_args")
        # Decode once in the CLI so malformed input fails before service IO.
        decode_public_request(verb, payload)
        return self.service.execute(verb, payload, self.context)


def main(argv=None, service=None) -> int:
    parser = argparse.ArgumentParser(prog="v28")
    parser.add_argument("--subject", required=True)
    parser.add_argument("--agent", required=True)
    parser.add_argument("verb")
    parser.add_argument("request_json")
    args = parser.parse_args(argv)
    if service is None:
        print("config_unknown", file=sys.stderr)
        return 2
    cli = V28Cli(service, subject=args.subject, agent=args.agent)
    payload = None
    try:
        payload = json.loads(args.request_json)
        result = cli.execute(args.verb, payload)
    except (ValueError, TypeError, json.JSONDecodeError):
        request_key = payload.get("request_key") if isinstance(payload, dict) else None
        print(json.dumps({"v": 1, "verb": args.verb, "request_key": request_key,
                          "ok": False, "disposition": "invalid", "result": None,
                          "error": {"code": "invalid_args", "retryable": False}},
                         sort_keys=True, separators=(",", ":")))
        return 2
    envelope = result.envelope.to_mapping() if hasattr(result.envelope, "to_mapping") else result.envelope
    print(json.dumps(envelope, sort_keys=True, separators=(",", ":")))
    return 0 if result.envelope.ok else 1
