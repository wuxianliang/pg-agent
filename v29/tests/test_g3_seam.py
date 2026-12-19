#!/usr/bin/env python3
"""V29 G3-S8 gate (1/4): the seam translates a closed envelope and refuses the rest."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29.exec import seam  # noqa: E402

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _envelope(**overrides) -> dict:
    base = {"schema": seam.SCHEMA, "v": seam.VERSION, "principal": "declared",
            "request_key": "k-1", "method": "get", "payload": {"obligation_id": "o-1"}}
    base.update(overrides)
    return base


def main() -> int:
    global CASES
    CASES = 0

    # 1. The method set is closed and complete.
    check(len(seam.METHODS) == 16, f"the seam translates 16 methods, saw {len(seam.METHODS)}")
    check(len(set(seam.METHODS)) == 16, "no duplicate method")

    # 2. A valid envelope translates and the principal comes from the session.
    translated = seam.translate(_envelope(), session_user="session-user")
    check(translated.method == "get", "the method survives translation")
    check(translated.principal == "session-user", "attribution follows session_user")
    check(translated.request_key == "k-1", "the request key survives")
    check(b"session-user" in translated.canonical, "the canonical form carries session_user")

    # 3. Every method maps to one SQL entrypoint.
    for method in seam.METHODS:
        payload = {"obligation_id": "o-1"}
        if method == "create":
            payload = {"external_execution_id": "e", "origin_execution_id": "o",
                       "compensation_policy_id": "p"}
        request = seam.translate(_envelope(method=method, payload=payload), session_user="u")
        name, _ = seam.to_sql_call(request)
        check(name == f"v29_exec.obligation_{method}", f"{method} maps to its entrypoint")

    # 4. Negatives: each is refused before any SQL could run.
    negatives = {
        "wrong schema": _envelope(schema="v29-exec-obligation/v1"),
        "wrong version": _envelope(v=2),
        "unknown method": _envelope(method="drop_everything"),
        "missing request_key": _envelope(request_key=""),
        "empty payload": _envelope(payload={}),
        "payload not an object": _envelope(payload=[1, 2]),
    }
    for label, value in negatives.items():
        try:
            seam.translate(value, session_user="u")
            check(False, f"{label} must be refused")
        except seam.SeamRefusal as exc:
            check(exc.code == "invalid_args", f"{label} is invalid_args")

    # 5. A non-JSON byte string is refused rather than raised as a decode error.
    try:
        seam.translate(b"{not json", session_user="u")
        check(False, "non-json bytes must be refused")
    except seam.SeamRefusal:
        check(True, "non-json bytes are refused")

    # 6. create requires its three identity keys.
    try:
        seam.translate(_envelope(method="create", payload={"obligation_id": "o"}),
                       session_user="u")
        check(False, "create without its identity keys must be refused")
    except seam.SeamRefusal as exc:
        check("external_execution_id" in exc.detail, "the refusal names the missing key")

    print(f"[passed] v29 g3 seam; cases={CASES}; stage=G3-S8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
