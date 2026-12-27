#!/usr/bin/env python3
"""R2-02 unit gate: trusted attempt identity builder."""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29.runtime.harness_runtime_identity import (  # noqa: E402
    AttemptIdentity,
    RuntimeIdentityError,
    build_attempt_identity,
)

CASES = 0
FAILS = 0
D = "a" * 64
BUDGET = {"depth": 1, "fuel": 1000000, "input_bytes": 65536, "memory_bytes": 1048576, "output_bytes": 65536, "table_elements": 1024}


def check(value: bool, name: str) -> None:
    global CASES, FAILS
    CASES += 1
    if not value:
        FAILS += 1
        print(f"FAIL {name}")


def ctx(**over):
    base = {
        "effect_id": "11111111-1111-4111-8111-111111111111",
        "fiber_id": "22222222-2222-4222-8222-222222222222",
        "episode_id": "33333333-3333-4333-8333-333333333333",
        "episode_epoch": 1,
        "attempt": 1,
        "fence": 0,
        "owner": "claim-owner",
        "request_actor": "principal",
        "pin_id": "44444444-4444-4444-8444-444444444444",
        "handler_key": "tool",
        "operation": "dispatch",
        "request_kind": "dispatch",
        "run_id": "55555555-5555-4555-8555-555555555555",
        "generation": 1,
    }
    base.update(over)
    return base


def ident(**over):
    base = {
        "found": True,
        "logical_artifact_id": "66666666-6666-4666-8666-666666666666",
        "build_id": "77777777-7777-4777-8777-777777777777",
        "approval_id": "88888888-8888-4888-8888-888888888888",
        "attestation_id": "99999999-9999-4999-8999-999999999999",
        "admission_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        "artifact_digest": D,
        "contract_digest": D,
        "descriptor_digest": D,
    }
    base.update(over)
    return base


def expect(reason: str, name: str, **kwargs) -> None:
    global CASES, FAILS
    try:
        build_attempt_identity(**kwargs)
    except RuntimeIdentityError as exc:
        CASES += 1
        if exc.reason != reason:
            FAILS += 1
            print(f"FAIL {name}: reason {exc.reason}")
        return
    CASES += 1
    print(f"FAIL {name}: no error")


def main() -> int:
    result = build_attempt_identity(context=ctx(), identity=ident(), budget=BUDGET, state_revision=3)
    check(isinstance(result, AttemptIdentity), "returns identity")
    check(len(result.binding_digest) == 64 and result.binding_digest == result.binding_digest.lower(), "binding digest hex")
    check(result.binding_object["v"] == 1 and result.binding_object["effect_kind"] == "tool_call", "binding base")
    check(result.binding_object["run_id"] == ctx()["run_id"] and result.binding_object["driving_generation"] == 1, "run pair")
    check(result.binding_object["pin_id"] == ctx()["pin_id"], "pin present")
    check(result.binding_object["build_id"] == ident()["build_id"], "build present")
    check(result.binding_object["admission_id"] == ident()["admission_id"], "admission present")
    check(result.contract_digest == D and result.descriptor_digest == D, "digests")
    check(result.budget_digest.startswith("") and len(result.budget_digest) == 64, "budget digest")
    check(result.state_revision == 3, "state revision")
    again = build_attempt_identity(context=ctx(), identity=ident(), budget=BUDGET, state_revision=3)
    check(again.binding_digest == result.binding_digest, "deterministic binding")
    no_run = build_attempt_identity(context={k: v for k, v in ctx().items() if k not in ("run_id", "generation")}, identity=ident(), budget=BUDGET)
    check("run_id" not in no_run.binding_object, "run optional")

    expect("invalid_identity", "bad context", context=[], identity=ident(), budget=BUDGET)
    expect("invalid_budget", "budget missing", context=ctx(), identity=ident(), budget={"depth": 1})
    expect("invalid_state_revision", "bad revision", context=ctx(), identity=ident(), budget=BUDGET, state_revision=-1)
    expect("identity_not_found", "not found", context=ctx(), identity={"found": False}, budget=BUDGET)
    for field in ("logical_artifact_id", "build_id", "approval_id", "attestation_id", "admission_id"):
        expect("identity_incomplete", f"missing {field}", context=ctx(), identity=ident(**{field: None}), budget=BUDGET)
    expect("invalid_identity", "bad digest", context=ctx(), identity=ident(contract_digest="x"), budget=BUDGET)
    expect("invalid_claim", "attempt 0", context=ctx(attempt=0), identity=ident(), budget=BUDGET)
    expect("invalid_claim", "fence > attempt", context=ctx(fence=2), identity=ident(), budget=BUDGET)
    expect("identity_incomplete", "missing actor", context=ctx(request_actor=""), identity=ident(), budget=BUDGET)
    expect("invalid_identity", "bad pin", context=ctx(pin_id="x"), identity=ident(), budget=BUDGET)
    expect("identity_incomplete", "missing handler", context=ctx(handler_key=""), identity=ident(), budget=BUDGET)
    expect("invalid_identity", "bad request kind", context=ctx(request_kind="observe"), identity=ident(), budget=BUDGET)
    expect("invalid_identity", "run without generation", context=ctx(generation=0), identity=ident(), budget=BUDGET)

    print(f"PASS: {CASES} cases" if not FAILS else f"FAIL: {FAILS}/{CASES}")
    return 0 if not FAILS else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        raise SystemExit(1)
