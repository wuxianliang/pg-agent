#!/usr/bin/env python3
"""Lane B narrow test: fake executor invocation boundary and receipt schema.

NON_AUTHORITATIVE_NARROW_TEST — disposable scratch database only; no gate run,
no authoritative evidence/handoff, no network, and no real provider.
"""
from __future__ import annotations

from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from v26.w5.lane_a.control import W5Scratch  # noqa: E402
from v26.w5.lane_b.builders import seed_external_compensation_fixture  # noqa: E402
from v26.w5.lane_b.drivers import control, create_intent  # noqa: E402
from v26.w5.lane_b.fake_executor import FakeExecutor, FakeExecutorBoundaryError, read_committed_dispatch  # noqa: E402
from v26.w5.lane_b.narrow import run_narrow  # noqa: E402


def main(t) -> None:
    with W5Scratch(prefix="v26-w5b-test-fakeexec-") as scratch:
        fx = scratch.connect("w5_fixture", "w5b_fakeexec_fx")
        owner = scratch.connect("w5_owner", "w5b_fakeexec_owner")
        auditor = scratch.connect("w5_auditor", "w5b_fakeexec_auditor")
        spec = seed_external_compensation_fixture(fx, "fakeexec-boundary", sealed=True)
        create = create_intent(owner, spec)
        claim = control(owner, spec, "claim")

        pre_error = None
        try:
            read_committed_dispatch(auditor, spec["execution_id"], spec["attempt"])
        except FakeExecutorBoundaryError as exc:
            pre_error = str(exc)
        t.check(
            "fake_executor_boundary",
            "PLANNED/CLAIMED without committed DISPATCHED outbound digest refuses executor invocation proof",
            pre_error is not None and "DISPATCHED" in pre_error,
            pre_error=pre_error,
            create_outcome=(create.get("result") or {}).get("outcome"),
            claim_outcome=(claim.get("result") or {}).get("outcome"),
        )

        dispatch = control(owner, spec, "dispatch")
        proof = read_committed_dispatch(auditor, spec["execution_id"], spec["attempt"])
        executor = FakeExecutor(script_id="narrow-fake-success", scripted_outcome="conditional_success")
        before = executor.snapshot()
        receipt = executor.invoke(proof, crash_window="narrow_committed_dispatch")
        after = executor.snapshot()

    required_bindings = (
        receipt is not None
        and receipt["schema"] == "w5-fake-executor-receipt-v1"
        and receipt["inverse_identity"] == {"fiber_id": spec["fiber_id"], "episode_id": spec["episode_id"], "seq": spec["seq"]}
        and receipt["execution_identity"]["execution_id"] == spec["execution_id"]
        and receipt["execution_identity"]["attempt"] == spec["attempt"]
        and receipt["execution_identity"]["idempotency_key"] == spec["idempotency_key"]
        and receipt["execution_identity"]["input_hash"] == spec["input_hash"]
        and receipt["execution_identity"]["fencing_token"] == spec["fencing_token"]
        and receipt["external_condition_id"] == spec["external_condition_id"]
        and len(receipt["condition_digest"]) == 64
        and receipt["scripted_outcome"] == "conditional_success"
        and receipt["evidence_origin"] == "fake_executor_spike"
    )
    t.check(
        "fake_executor_receipt_schema",
        "receipt binds inverse identity, execution identity, condition digest/id, scripted outcome, and fake provenance",
        required_bindings,
        receipt={key: receipt.get(key) for key in ("schema", "receipt_id", "inverse_identity", "execution_identity", "external_condition_id", "scripted_outcome", "evidence_origin")} if receipt else None,
    )
    t.check(
        "fake_executor_counters",
        "invocation index is monotonic and independent harness-side send/effect logs are exposed",
        before["send_counter"] == 0
        and after["send_counter"] == 1
        and receipt["fake_invocation_index"] == 1
        and receipt["no_new_effect_log_position"] == 1
        and after["effect_log_position"] == 1
        and len(after["invocation_log"]) == 1
        and len(after["effect_log"]) == 1,
        before=before,
        after_summary={"send_counter": after["send_counter"], "invocation_index": after["invocation_index"], "effect_log_position": after["effect_log_position"]},
        receipt_counters={"fake_invocation_index": receipt["fake_invocation_index"], "no_new_effect_log_position": receipt["no_new_effect_log_position"]},
    )
    t.check(
        "fake_executor_boundary",
        "proof is backed by the committed dispatched row and digest, not by SQL transaction-local counters",
        proof.compensation_status == "dispatched"
        and len(proof.outbound_digest) == 64
        and proof.execution_id == spec["execution_id"]
        and (dispatch.get("result") or {}).get("outcome") == "INTENT_DISPATCHED",
        dispatch_outcome=(dispatch.get("result") or {}).get("outcome"),
        proof_status=proof.compensation_status,
        outbound_digest_len=len(proof.outbound_digest),
    )


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_fake_executor_boundary", main))
