#!/usr/bin/env python3
"""V28 M3 CLI role, ownership, visibility, and route-boundary vectors."""
from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.s1.setup_db import server_helper_scope
from v28.api.cli import V28Cli, main as cli_main
from v28.contracts import (INTERNAL_VERBS, CardSubmitRequest, EpicPauseRequest,
    WireEnvelope)
from v28.control.commands import ExecutionResult
from v28.tests.harness import n1_harness, scratch_pg
from v28.tests.test_vertical_slice import Slice, check, code, ctx, ok, req, review_evidence, uid


def _dispatch_ids_for_epic(s, epic_id):
    connection = s.scratch.connect(service=True)
    try:
        with connection.cursor() as cur:
            cur.execute("SELECT dispatch_id::text FROM v28.dispatch_intents WHERE card_id IN (SELECT card_id FROM v28.cards WHERE epic_id=%s)", (epic_id,))
            return {row[0] for row in cur.fetchall()}
    finally:
        connection.rollback(); connection.close()


def run(s):
    cli = V28Cli(s.service, subject="subject-agent-a", agent="agent-a")
    card = s.card()
    denied = cli.execute("epic_pause", req(EpicPauseRequest, request_key=uid(),
        epic_id=card["epic"], expected_epic_revision=3, reason="no"))
    check(code(denied) == "permission_denied", "CLI exact role admission")
    evidence_id = review_evidence(s, card, 3)
    foreign = V28Cli(s.service, subject="subject-agent-b", agent="agent-b")
    submitted = foreign.execute("card_submit", req(CardSubmitRequest, request_key=uid(),
        card_id=card["card"], expected_card_revision=3, claim_id=card["claim"]["claim_id"],
        expected_claim_epoch=1, evidence_ids=[evidence_id]))
    check(not submitted.envelope.ok, "CLI exact ownership admission")
    check(code(submitted) in {"stale_epoch", "invalid_state", "permission_denied"},
          "CLI ownership typed rejection")
    extra = req(CardSubmitRequest, request_key=uid(), card_id=card["card"],
        expected_card_revision=3, claim_id=card["claim"]["claim_id"],
        expected_claim_epoch=1, evidence_ids=[evidence_id])
    extra["actor_principal"] = uid()
    try:
        cli.execute("card_submit", extra)
    except ValueError:
        check(True, "CLI request cannot choose actor")
    else:
        raise AssertionError("CLI accepted caller actor")
    for verb in INTERNAL_VERBS:
        try:
            cli.execute(verb, {})
        except ValueError:
            check(True, "internal CLI verb absent")
        else:
            raise AssertionError(f"internal CLI verb exposed: {verb}")
    # Scan visibility is restricted to the authenticated coordinator's Epic scope.
    first = s.card()
    second = s.card()
    ok(s.create(first), "visible dispatch")
    ok(s.create(second), "hidden dispatch")
    coordinator = s.identities["subject-coordinator"]
    s.registry._bindings["subject-coordinator"] = type(coordinator)(
        coordinator.principal, coordinator.role, coordinator.agents,
        frozenset({first["epic"]}), coordinator.may_assign_agents)
    try:
        scoped = V28Cli(s.service, subject="subject-coordinator", agent="coordinator")
        visible = ok(scoped.execute("dispatch_scan", {"after": None, "limit": 128}), "scoped scan")
        visible_dispatches = _dispatch_ids_for_epic(s, first["epic"])
        check(visible["items"] and all(item["dispatch"]["dispatch_id"] in visible_dispatches for item in visible["items"]),
              "CLI resource visibility")
    finally:
        s.registry._bindings["subject-coordinator"] = coordinator
    class FakeService:
        def __init__(self, result):
            self.result = result
        def execute(self, verb, value, context):
            return self.result
    success = ExecutionResult(WireEnvelope(1, "epic_pause", "k", True, "committed",
        {"epic_id": card["epic"], "revision": 4, "status": "paused"}, None), True)
    failure = ExecutionResult(WireEnvelope(1, "epic_pause", "k", False, "rejected", None,
        {"code": "permission_denied", "retryable": False}), False)
    def invoke(args, service):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            status = cli_main(args, service=service)
        return status, stdout.getvalue(), stderr.getvalue()
    status, output, _ = invoke(["--subject", "subject-coordinator", "--agent", "coordinator",
        "epic_pause", json.dumps(req(EpicPauseRequest, request_key="k", epic_id=card["epic"],
            expected_epic_revision=3, reason="ok"))], FakeService(success))
    check(status == 0 and json.loads(output)["ok"] is True, "CLI success exit zero")
    status, output, _ = invoke(["--subject", "subject-agent-a", "--agent", "agent-a",
        "epic_pause", json.dumps(req(EpicPauseRequest, request_key="k", epic_id=card["epic"],
            expected_epic_revision=3, reason="no"))], FakeService(failure))
    check(status == 1 and json.loads(output)["error"]["code"] == "permission_denied",
          "CLI typed error exit one")
    status, output, _ = invoke(["--subject", "s", "--agent", "a", "epic_pause", "{"],
        FakeService(success))
    malformed = json.loads(output)
    check(status == 2 and malformed["error"]["code"] == "invalid_args",
          "CLI malformed JSON typed error")
    check(set(malformed) == {"v", "verb", "request_key", "ok", "disposition", "result", "error"}
          and malformed["v"] == 1 and malformed["verb"] == "epic_pause"
          and malformed["request_key"] is None and malformed["disposition"] == "invalid"
          and malformed["result"] is None, "CLI malformed JSON returns full WireEnvelope")
    status, output, _ = invoke(["--subject", "s", "--agent", "a", "debt_proof_record", "{}"],
        FakeService(success))
    check(status == 2 and json.loads(output)["error"]["code"] == "invalid_args",
          "CLI internal route absent from process entry point")
    print("[passed] cli")
    return 0


def main():
    with server_helper_scope(), scratch_pg() as scratch:
        with n1_harness(scratch, "cli", [{"kind": "final", "text": "done"}]) as n1:
            return run(Slice(scratch, n1, "cli"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
