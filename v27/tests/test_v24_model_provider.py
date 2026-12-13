#!/usr/bin/env python3
"""Standalone N2 v24_model gateway capability and uncertainty gate."""
from __future__ import annotations

import dataclasses
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v15.provider.errors import ProviderRejected, ProviderUncertain, detail  # noqa: E402
from v24.host.worker import DispatchOutcome  # noqa: E402
from v27.providers.base import DispatchIdentity, GatewayContext, GatewayDispatch, ProviderBudget  # noqa: E402
from v27.providers.v24_model import V24ModelGateway  # noqa: E402

CASES = 0


def check(condition: bool, message: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(message)


def identity() -> DispatchIdentity:
    return DispatchIdentity(
        attempt_id="a" * 64,
        run_id="00000000-0000-0000-0000-000000000001",
        scope_id="00000000-0000-0000-0000-000000000002",
        effect_id="00000000-0000-0000-0000-000000000003",
        driver_epoch="7",
        task_id="00000000-0000-0000-0000-000000000004",
        kind="model_call",
        canonical_payload_digest="b" * 64,
    )


def dispatch(fn, ident=None, context=None):
    return GatewayDispatch(ident or identity(), fn, context)


def context_for(ident) -> GatewayContext:
    budget = ProviderBudget(status_query_budget=2, cleanup_ms=5)
    return GatewayContext(
        principal_ref="principal-fixture",
        session_id="00000000-0000-0000-0000-000000000010",
        run_id=ident.run_id,
        binding_generation=1,
        incarnation_id="incarnation-fixture",
        registration_seq=1,
        identity=ident,
        attempt_sequence=1,
        fence_digest="c" * 64,
        catalog_digest="d" * 64,
        budget_digest=budget.digest,
        budget=budget,
    )


def main() -> int:
    gateway = V24ModelGateway()
    vectors = json.loads((HERE / "vectors" / "provider_gateway_golden.json").read_text(encoding="utf-8"))
    caps = gateway.capabilities()
    contract = gateway.contract()
    contract_row = vectors["n5_provider_contracts"]["v24_model"]
    check(contract.capabilities == caps, "v24 model capabilities diverged from contract")
    check(contract.to_mapping() == {key: value for key, value in contract_row.items() if key != "digest"},
          "v24 model contract shape mismatch")
    check(contract.digest == contract_row["digest"], "v24 model contract digest mismatch")
    check(contract.secret_policy == "legacy_external" and contract.budget_enforcement == "none",
          "v24 model contract overclaimed secret or budget surface")
    check(contract.conformance_only is False, "v24 model incorrectly marked conformance-only")
    check(caps.model is True, "v24 model capability missing")
    check((caps.tool, caps.process, caps.wasm) == (False, False, False), "executor capabilities overreported")
    check((caps.interrupt, caps.subscribe, caps.status, caps.reconcile) == (False, False, False, False),
          "unavailable v24 model capabilities overreported")
    check(caps.cleanup is True, "trivial no-handle cleanup should be complete")

    owner = gateway.start("owner", {"run_id": "r"}, {"tools": []})
    check(owner.owner_key == "owner", "owner not preserved")

    ident = identity()
    outcome = DispatchOutcome("responded", value=(200, b"{}", 3), wall_ms=3)
    result = gateway.send(owner, dispatch(lambda: outcome, ident))
    check(result.disposition == "responded" and result.value is outcome and result.cleanup == "complete",
          "responded outcome altered")

    valid_context = context_for(ident)
    result = gateway.send(owner, dispatch(lambda: outcome, ident, valid_context), context=valid_context)
    check(result.disposition == "responded", "valid optional context rejected")
    result = gateway.send(owner, dispatch(lambda: outcome, ident), context=valid_context)
    check(result.disposition == "responded", "explicit migration context rejected")
    wrong_ident = dataclasses.replace(ident, attempt_id="attempt-context-mismatch")
    wrong_context = context_for(wrong_ident)
    called = []
    def forbidden_operation():
        called.append(True)
        return outcome
    try:
        gateway.send(owner, dispatch(forbidden_operation, ident), context=wrong_context)
    except ValueError as exc:
        check("context_identity_mismatch" in str(exc), "wrong context rejection code")
    else:
        raise AssertionError("mismatched optional context accepted")
    check(called == [], "mismatched context reached provider operation")
    check(result.digest and result.wall_ms == 3, "responded digest/wall missing")

    rejected = DispatchOutcome("known-not-sent", error=ProviderRejected(detail("rejected")), wall_ms=2)
    result = gateway.send(owner, dispatch(lambda: rejected, ident))
    check(result.disposition == "known_not_sent" and result.cleanup == "complete" and result.residual_debt is None,
          "explicit rejection was not known_not_sent")

    uncertain = DispatchOutcome("send-uncertain", error=ProviderUncertain(detail("transport")), wall_ms=4)
    result = gateway.send(owner, dispatch(lambda: uncertain, ident))
    check(result.disposition == "send_uncertain" and result.cleanup == "unknown",
          "uncertain outcome not preserved")
    check(result.residual_debt is not None and result.residual_debt["reconcile"] == "unsupported",
          "uncertain outcome missing unsupported-reconcile debt")

    def raises_rejected():
        raise ProviderRejected(detail("admission"))

    result = gateway.send(owner, dispatch(raises_rejected, ident))
    check(result.disposition == "known_not_sent", "direct rejection misclassified")

    def raises_oserror():
        raise OSError("simulated transport uncertainty")

    result = gateway.send(owner, dispatch(raises_oserror, ident))
    check(result.disposition == "send_uncertain", "OSError must not become known_not_sent")
    check(result.cleanup == "unknown" and result.residual_debt is not None, "OSError debt missing")

    check(gateway.status(owner, ident) == "unknown", "status must be unknown-only")
    reconcile = gateway.reconcile(owner, ident, {"late": True})
    check(reconcile.disposition == "send_uncertain" and reconcile.residual_debt is not None,
          "unsupported reconcile was embellished")
    check(gateway.interrupt(owner, "rk").accepted is False, "interrupt falsely accepted")
    check(gateway.interrupt(owner, "rk").delivery == "not_dispatched", "interrupt delivery wrong")
    check(gateway.cleanup(owner).state == "complete", "no-handle cleanup should complete")
    check(tuple(gateway.subscribe(owner)) == (), "subscribe must be empty")
    gateway.close(owner)

    original = ident.to_mapping()
    check(ident.to_mapping() == original and original["attempt_id"] == "a" * 64,
          "gateway rewrote dispatch identity")

    text = (ROOT / "v27" / "providers" / "v24_model.py").read_text(encoding="utf-8")
    check(re.search(r"(?m)^\s*(?:import|from)\s+(?:socket|urllib|requests|psycopg)\b", text) is None,
          "v24_model imports network/DB modules")
    check(re.search(r"\b(?:SELECT|INSERT|UPDATE|DELETE)\s+|\.execute\s*\(", text, re.I) is None,
          "v24_model contains SQL")
    check("DEEPSEEK_API_KEY" not in text and "OPENAI_API_KEY" not in text and "Authorization" not in text,
          "v24_model contains secret surface")

    print(f"[passed] v27 N2 v24 model provider gateway; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
