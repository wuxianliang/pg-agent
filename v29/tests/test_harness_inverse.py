#!/usr/bin/env python3
"""V29 G5H H3-02: closed-op inverse coordinator unit tests.

Pure unit tests only: no PostgreSQL, no SQL, no provider, no network.  The
coordinator is exercised through fake ports; migration-18-shaped append
requests are decoded and checked without invoking a database.

Run with:

    uv run --frozen python v29/tests/test_harness_inverse.py
"""
from __future__ import annotations

import dataclasses
import json
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.contracts.envelope import canonical_digest, canonical_json_bytes  # noqa: E402
from v29.runtime import harness_inverse as hi  # noqa: E402

CASES = 0
_ABSENT = object()

EPISODE_ID = "11111111-1111-4111-8111-111111111111"
FIBER_ID = "22222222-2222-4222-8222-222222222222"
OTHER_EPISODE_ID = "33333333-3333-4333-8333-333333333333"
OTHER_FIBER_ID = "44444444-4444-4444-8444-444444444444"
CHILD_FIBER_ID = "55555555-5555-4555-8555-555555555555"
ORIGIN_EFFECT_ID = "66666666-6666-4666-8666-666666666666"
ATTEMPT_ID = "77777777-7777-4777-8777-777777777777"
INVERSE_EFFECT_ID = "88888888-8888-4888-8888-888888888888"
BUILD_ID = "99999999-9999-4999-8999-999999999999"
RUN_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
PIN_ID_1 = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
PIN_ID_2 = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
DEBT_ID = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
OTHER_DEBT_ID = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
STEP_ID = "ffffffff-ffff-4fff-8fff-ffffffffffff"
DIGEST_A = "a" * 64
DIGEST_B = "b" * 64
DIGEST_C = "c" * 64
DIGEST_D = "d" * 64
EPOCH = 1
CONTRACT_VERSION = "contract-v1"
REQUEST_KEYS = frozenset({
    "v", "operation", "effect_id", "harness_attempt_id",
    "expected_entity_seq", "event_kind", "payload", "binding_digest",
})
STARTED_PAYLOAD_REQUIRED = frozenset({
    "v", "harness_attempt_id", "effect_id", "request_kind", "fiber_id",
    "episode_id", "episode_epoch", "attempt", "fence", "binding_digest",
    "request_digest", "input_digest", "origin_effect_id", "contribution_id",
    "contribution_seq", "inverse_op", "inverse_digest", "build_id",
})
DONE_PAYLOAD_REQUIRED = frozenset({
    "v", "harness_attempt_id", "effect_id", "request_kind", "fiber_id",
    "episode_id", "episode_epoch", "attempt", "fence", "binding_digest",
    "request_digest", "input_digest", "origin_effect_id", "contribution_id",
    "contribution_seq", "inverse_op", "result", "audit_only", "build_id",
})


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def _response(disposition: str) -> dict[str, Any]:
    success = disposition in ("committed", "replay")
    return {
        "v": 1,
        "disposition": disposition,
        "entity_seq": 2 if success else None,
        "global_seq": 9 if success else None,
        "event_id": str(uuid.uuid4()) if success else None,
        "reason": None if success else "event_conflict",
    }


def _episode(**overrides: Any) -> dict[str, Any]:
    episode = {
        "episode_id": EPISODE_ID,
        "fiber_id": FIBER_ID,
        "epoch": EPOCH,
        "state": "closing",
    }
    episode.update(overrides)
    return episode


def _default_descriptor(kind: str, seq: int) -> dict[str, Any]:
    if kind == "child":
        return {"child_fiber_id": CHILD_FIBER_ID}
    if kind == "listener":
        return {"event": "evt", "listener_id": f"listener-{seq}"}
    return {"service": f"service-{seq}"}


def _default_inverse(kind: str) -> dict[str, Any]:
    return {"op": hi.KIND_OPS.get(kind, "delete_row")}


def _contribution(seq: int, kind: str = "service", **overrides: Any) -> dict[str, Any]:
    explicit = set(overrides)
    descriptor = overrides.get("descriptor", _default_descriptor(kind, seq))
    inverse = overrides.get("inverse", _default_inverse(kind))
    contract_version = overrides.get("contract_version", CONTRACT_VERSION)
    contribution = {
        "contribution_id": str(uuid.uuid4()),
        "fiber_id": FIBER_ID,
        "episode_id": EPISODE_ID,
        "epoch": EPOCH,
        "seq": seq,
        "kind": kind,
        "descriptor": descriptor,
        "descriptor_digest": (
            canonical_digest(descriptor) if isinstance(descriptor, Mapping) else "0" * 64
        ),
        "inverse": inverse,
        "inverse_digest": (
            canonical_digest(inverse) if isinstance(inverse, Mapping) else "0" * 64
        ),
        "contract_version": contract_version,
        "contract_digest": (
            canonical_digest(contract_version) if isinstance(contract_version, str) else "0" * 64
        ),
    }
    contribution.update(overrides)
    if "descriptor" in explicit and "descriptor_digest" not in explicit:
        if isinstance(contribution["descriptor"], Mapping):
            contribution["descriptor_digest"] = canonical_digest(contribution["descriptor"])
    if "inverse" in explicit and "inverse_digest" not in explicit:
        if isinstance(contribution["inverse"], Mapping):
            contribution["inverse_digest"] = canonical_digest(contribution["inverse"])
    if "contract_version" in explicit and "contract_digest" not in explicit:
        if isinstance(contribution["contract_version"], str):
            contribution["contract_digest"] = canonical_digest(contribution["contract_version"])
    return contribution


def _binding(**overrides: Any) -> dict[str, Any]:
    binding = {
        "harness_attempt_id": str(uuid.uuid4()),
        "effect_id": str(uuid.uuid4()),
        "attempt": 1,
        "fence": 0,
        "binding_digest": DIGEST_A,
        "request_digest": DIGEST_B,
        "input_digest": DIGEST_C,
        "origin_effect_id": ORIGIN_EFFECT_ID,
        "build_id": BUILD_ID,
    }
    binding.update(overrides)
    return binding


def _with_binding(contribution: dict[str, Any], **binding_overrides: Any) -> dict[str, Any]:
    contribution = dict(contribution)
    contribution["event_binding"] = _binding(**binding_overrides)
    return contribution


def _plan(
    *contributions: Any,
    episode: Any = None,
    pins: Any = (),
) -> hi.InversePlan:
    return hi.plan_inverse(
        episode if episode is not None else _episode(), list(contributions), pins,
    )


def _item_mapping(item: hi.InverseItem, **overrides: Any) -> dict[str, Any]:
    mapping = {
        "seq": item.seq,
        "contribution_id": item.contribution_id,
        "kind": item.kind,
        "op": item.op,
        "inverse_digest": item.inverse_digest,
        "fiber_id": item.fiber_id,
        "episode_id": item.episode_id,
        "episode_epoch": item.episode_epoch,
        "origin_effect_id": item.origin_effect_id,
        "event_binding": _binding(),
    }
    mapping.update(overrides)
    return mapping


class FakePorts:
    """In-memory ports with configurable outcomes and ordered call logging."""

    def __init__(
        self,
        *,
        responses: list[Any] | None = None,
        apply_results: list[Any] | None = None,
        debt_results: list[Any] | None = None,
        apply_exception: Any = None,
        debt_exception: Any = None,
        event_exception: Any = None,
        replay_on_duplicate: bool = False,
        seen_requests: set[bytes] | None = None,
    ) -> None:
        self.responses = list(responses) if responses is not None else []
        self.apply_results = list(apply_results) if apply_results is not None else []
        self.debt_results = list(debt_results) if debt_results is not None else []
        self.apply_exception = apply_exception
        self.debt_exception = debt_exception
        self.event_exception = event_exception
        self.replay_on_duplicate = replay_on_duplicate
        self.seen_requests = seen_requests if seen_requests is not None else set()
        self.event_requests: list[bytes] = []
        self.events: list[dict[str, Any]] = []
        self.applied: list[hi.InverseItem] = []
        self.debts: list[tuple[hi.InverseItem, str]] = []
        self.calls: list[tuple[Any, ...]] = []

    @staticmethod
    def _pop_exception(value: Any) -> Any:
        if isinstance(value, list):
            return value.pop(0) if value else None
        return value

    def event_append(self, request: bytes) -> Any:
        self.calls.append(("event", request))
        exception = self._pop_exception(self.event_exception)
        if exception is not None:
            raise exception
        self.event_requests.append(request)
        parsed = json.loads(request.decode("utf-8"))
        self.events.append(parsed)
        if self.responses:
            response = self.responses.pop(0)
        elif self.replay_on_duplicate:
            if request in self.seen_requests:
                response = _response("replay")
            else:
                self.seen_requests.add(request)
                response = _response("committed")
        else:
            response = _response("committed")
        if isinstance(response, Exception):
            raise response
        return response

    def apply_inverse(self, item: hi.InverseItem) -> Any:
        self.calls.append(("apply", item))
        self.applied.append(item)
        exception = self._pop_exception(self.apply_exception)
        if exception is not None:
            raise exception
        if self.apply_results:
            result = self.apply_results.pop(0)
            if isinstance(result, Exception):
                raise result
            return result
        return True

    def record_debt(self, item: hi.InverseItem, reason: str) -> Any:
        self.calls.append(("debt", item, reason))
        self.debts.append((item, reason))
        exception = self._pop_exception(self.debt_exception)
        if exception is not None:
            raise exception
        if self.debt_results:
            result = self.debt_results.pop(0)
            if isinstance(result, Exception):
                raise result
            return result
        return DEBT_ID


# ---------------------------------------------------------------------------
# Surface / purity
# ---------------------------------------------------------------------------


def test_surface() -> None:
    check(hi.STATUS_READY == "ready", "ready status")
    check(hi.STATUS_BLOCKED == "blocked", "blocked status")
    check(hi.STATUS_REFUSED == "refused", "refused status")
    check(hi.STATUS_NOOP == "noop", "noop status")
    check(hi.RUN_STATUS_COMPLETE == "complete", "complete run status")
    check(hi.RUN_STATUS_FAILED == "failed", "failed run status")
    check(hi.OP_DELETE_ROW == "delete_row", "delete_row op")
    check(hi.OP_DISPOSE_CHILD == "dispose_child", "dispose_child op")
    check(hi.KIND_OPS == {
        "service": "delete_row", "listener": "delete_row", "child": "dispose_child",
    }, "closed kind->op mapping")
    check(hi.SUPPORTED_KINDS == frozenset({"service", "listener", "child"}), "closed kinds")
    check(hi.SUPPORTED_OPS == frozenset({"delete_row", "dispose_child"}), "closed ops")
    check(hi.EVENT_INVERSE_STARTED == "harness.inverse_started", "inverse_started kind")
    check(hi.EVENT_INVERSE_DONE == "harness.inverse_done", "inverse_done kind")
    check(hi.EVENT_FAILED_REASON_CODE == "inverse_failed", "failed reason code")
    check(hi.DEFAULT_START_EXPECTED_ENTITY_SEQ == 2, "started expected seq")
    check(hi.DEFAULT_DONE_EXPECTED_ENTITY_SEQ == 3, "done expected seq")
    check(hi.MAX_EVENT_PAYLOAD_BYTES == 65_536, "payload cap")
    check(callable(hi.plan_inverse), "plan_inverse callable")
    check(callable(hi.run_inverse), "run_inverse callable")
    check(callable(hi.verify_postcondition), "verify_postcondition callable")
    check(not hasattr(hi, "run_teardown"), "no teardown implementation")
    check(not hasattr(hi, "teardown"), "no teardown helper")
    source = Path(hi.__file__).read_text(encoding="utf-8")
    for forbidden in (
        "import psycopg", "from psycopg", "import sqlite3", "from sqlite3",
        "subprocess", "INSERT INTO", "UPDATE v29_cordis", "DELETE FROM",
        "CREATE TABLE", "def run_teardown", "def teardown",
    ):
        check(forbidden not in source, f"module has no forbidden token: {forbidden}")
    check("harness_event_append" in source, "module documents the append boundary")
    check("def plan_inverse" in source, "plan_inverse defined in module")
    check("def run_inverse" in source, "run_inverse defined in module")
    check("def verify_postcondition" in source, "verify_postcondition defined in module")


# ---------------------------------------------------------------------------
# Episode validation
# ---------------------------------------------------------------------------


def test_episode_validation() -> None:
    contribution = _contribution(1)
    ready = _plan(contribution)
    check(ready.status == hi.STATUS_READY, "closing episode is ready")
    check(ready.episode_id == EPISODE_ID, "plan keeps episode id")
    check(ready.reason is None, "ready plan has no reason")
    check(ready.refused is None, "ready plan has no refusal")

    noop = _plan()
    check(noop.status == hi.STATUS_NOOP, "empty contributions is noop")
    check(noop.items == (), "noop has no items")
    check(noop.reason is None, "noop has no reason")

    for state in ("active", "reloading", "closed", "unknown"):
        plan = _plan(contribution, episode=_episode(state=state))
        check(plan.status == hi.STATUS_REFUSED, f"state {state} refused")
        check(plan.reason == hi.REASON_EPISODE_NOT_CLOSING, f"state {state} reason")
        check(plan.refused is not None, f"state {state} has refusal record")
        check(plan.refused.seq is None, f"state {state} refusal has no seq")

    missing_state = _plan(contribution, episode={"episode_id": EPISODE_ID, "fiber_id": FIBER_ID, "epoch": EPOCH})
    check(missing_state.status == hi.STATUS_REFUSED, "missing state refused")
    check(missing_state.reason == hi.REASON_EPISODE_NOT_CLOSING, "missing state reason")

    declared = _plan(contribution, episode=_episode(state="active", closing=True))
    check(declared.status == hi.STATUS_READY, "caller-declared closing accepted")
    declared2 = _plan(contribution, episode=_episode(state="active", declared_closing=True))
    check(declared2.status == hi.STATUS_READY, "declared_closing accepted")
    declared3 = _plan(contribution, episode=_episode(state="active", is_closing=True))
    check(declared3.status == hi.STATUS_READY, "is_closing accepted")
    declared_missing = _plan(
        contribution,
        episode={"episode_id": EPISODE_ID, "fiber_id": FIBER_ID, "epoch": EPOCH, "closing": True},
    )
    check(declared_missing.status == hi.STATUS_READY, "closing flag without state accepted")
    closed_declared = _plan(contribution, episode=_episode(state="closed", closing=True))
    check(closed_declared.status == hi.STATUS_REFUSED, "closed episode cannot be declared closing")
    truthy_flag = _plan(contribution, episode=_episode(state="active", closing=1))
    check(truthy_flag.status == hi.STATUS_REFUSED, "non-bool closing flag is not a declaration")

    check(
        _plan(_contribution(1, epoch=0), episode=_episode(epoch=0)).status == hi.STATUS_READY,
        "epoch 0 accepted in plan",
    )
    epoch_alias = _episode()
    epoch_alias.pop("epoch")
    epoch_alias["episode_epoch"] = EPOCH
    check(_plan(contribution, episode=epoch_alias).status == hi.STATUS_READY, "episode_epoch alias accepted")
    check(
        _plan(contribution, episode=_episode(episode_id="not-a-uuid")).reason == hi.REASON_INVALID_EPISODE,
        "invalid episode_id refused",
    )
    check(
        _plan(contribution, episode=_episode(fiber_id="not-a-uuid")).reason == hi.REASON_INVALID_EPISODE,
        "invalid fiber_id refused",
    )
    check(
        _plan(contribution, episode=_episode(epoch="1")).reason == hi.REASON_INVALID_EPISODE,
        "non-int epoch refused",
    )
    check(
        _plan(contribution, episode=_episode(epoch=-1)).reason == hi.REASON_INVALID_EPISODE,
        "negative epoch refused",
    )
    check(
        _plan(contribution, episode=_episode(state=7)).reason == hi.REASON_INVALID_EPISODE,
        "non-text state refused",
    )
    check(
        _plan(contribution, episode="not-an-episode").reason == hi.REASON_INVALID_EPISODE,
        "non-record episode refused",
    )
    check(
        hi.plan_inverse(None, [contribution], []).reason == hi.REASON_INVALID_EPISODE,
        "None episode refused",
    )
    empty_nonclosing = _plan(episode=_episode(state="active"))
    check(empty_nonclosing.status == hi.STATUS_REFUSED, "empty non-closing episode still refused")


# ---------------------------------------------------------------------------
# Ordering and closed ops
# ---------------------------------------------------------------------------


def test_ordering_and_ops() -> None:
    service = _contribution(1, "service")
    listener = _contribution(2, "listener")
    child = _contribution(3, "child")
    plan = _plan(service, child, listener)
    check(plan.status == hi.STATUS_READY, "mixed kinds plan ready")
    check(plan.ready is True, "ready property")
    check(len(plan.items) == 3, "all contributions planned")
    check([item.seq for item in plan.items] == [3, 2, 1], "strict seq DESC")
    check([item.kind for item in plan.items] == ["child", "listener", "service"], "kind order")
    check([item.op for item in plan.items] == ["dispose_child", "delete_row", "delete_row"], "op mapping")
    check(plan.items[0].contribution_id == child["contribution_id"], "child id preserved")
    check(plan.items[1].contribution_id == listener["contribution_id"], "listener id preserved")
    check(plan.items[2].contribution_id == service["contribution_id"], "service id preserved")
    check(plan.items[0].inverse_digest == child["inverse_digest"], "child inverse digest preserved")
    check(plan.items[1].inverse_digest == listener["inverse_digest"], "listener inverse digest preserved")
    check(plan.items[2].inverse_digest == service["inverse_digest"], "service inverse digest preserved")
    check(plan.items[0].child_fiber_id == CHILD_FIBER_ID, "child descriptor extracted")
    check(plan.items[1].child_fiber_id is None, "listener has no child id")
    check(plan.items[2].child_fiber_id is None, "service has no child id")
    check(all(item.episode_epoch == EPOCH for item in plan.items), "episode epoch carried")
    check(all(item.fiber_id == FIBER_ID for item in plan.items), "fiber id carried")
    check(all(item.episode_id == EPISODE_ID for item in plan.items), "episode id carried")
    check(all(item.executable for item in plan.items), "items executable")
    check(len(plan.executable_items) == 3, "executable_items property")
    check(all(item.contribution_seq == item.seq for item in plan.items), "contribution_seq alias")
    check(plan.items[0].descriptor_digest == child["descriptor_digest"], "descriptor digest preserved")
    check(plan.items[0].contract_digest == child["contract_digest"], "contract digest preserved")

    single_service = _plan(_contribution(0, "service"))
    check(single_service.status == hi.STATUS_READY, "seq 0 accepted")
    check(single_service.items[0].seq == 0, "seq 0 preserved")
    check(single_service.items[0].op == "delete_row", "service op")
    single_listener = _plan(_contribution(7, "listener"))
    check(single_listener.items[0].op == "delete_row", "listener op")
    single_child = _plan(_contribution(7, "child"))
    check(single_child.items[0].op == "dispose_child", "child op")

    keyed = {service["contribution_id"]: service, listener["contribution_id"]: listener}
    keyed_plan = hi.plan_inverse(_episode(), keyed, [])
    check([item.seq for item in keyed_plan.items] == [2, 1], "mapping collection accepted")
    generator_plan = hi.plan_inverse(_episode(), (c for c in (service, listener)), [])
    check([item.seq for item in generator_plan.items] == [2, 1], "generator collection accepted")
    mapping_plan = hi.plan_inverse(_episode(), service, [])
    check(mapping_plan.items[0].seq == 1, "single contribution mapping accepted")
    check(plan.refused is None and plan.blocked_item is None, "ready plan has no stop record")


# ---------------------------------------------------------------------------
# Refusals: closed set, descriptors and digests
# ---------------------------------------------------------------------------


def _refused(contribution: Any, expected_reason: str, label: str) -> hi.InversePlan:
    plan = _plan(contribution)
    check(plan.status == hi.STATUS_REFUSED, f"{label}: refused")
    check(plan.reason == expected_reason, f"{label}: reason {expected_reason}, got {plan.reason}")
    check(plan.refused is not None, f"{label}: refusal record")
    check(plan.refused.reason == expected_reason, f"{label}: refusal reason")
    return plan


def test_unsupported_refusals() -> None:
    _refused(_contribution(1, "cell"), hi.REASON_UNSUPPORTED_INVERSE, "cell kind")
    _refused(_contribution(1, "reservation"), hi.REASON_UNSUPPORTED_INVERSE, "reservation kind")
    _refused(_contribution(1, "SERVICE"), hi.REASON_UNSUPPORTED_INVERSE, "case-sensitive kind")
    missing_kind = _contribution(1)
    missing_kind.pop("kind")
    _refused(missing_kind, hi.REASON_UNSUPPORTED_INVERSE, "missing kind")
    _refused(
        _contribution(1, "service", inverse={"op": "dispose_child"}),
        hi.REASON_UNSUPPORTED_INVERSE, "service wrong op",
    )
    _refused(
        _contribution(1, "listener", inverse={"op": "dispose_child"}),
        hi.REASON_UNSUPPORTED_INVERSE, "listener wrong op",
    )
    _refused(
        _contribution(1, "child", inverse={"op": "delete_row"}),
        hi.REASON_UNSUPPORTED_INVERSE, "child wrong op",
    )
    _refused(
        _contribution(1, "service", inverse={"op": "delete_row", "target": "x"}),
        hi.REASON_UNSUPPORTED_INVERSE, "service inverse extra key",
    )
    _refused(
        _contribution(1, "child", inverse={"op": "dispose_child", "x": 1}),
        hi.REASON_UNSUPPORTED_INVERSE, "child inverse extra key",
    )
    _refused(_contribution(1, "service", inverse=None), hi.REASON_UNSUPPORTED_INVERSE, "missing inverse")
    _refused(_contribution(1, "service", inverse=[]), hi.REASON_UNSUPPORTED_INVERSE, "non-object inverse")
    _refused(_contribution(1, "service", inverse={"op": "DELETE_ROW"}), hi.REASON_UNSUPPORTED_INVERSE, "case-sensitive op")
    _refused(_contribution(1, "service", inverse={}), hi.REASON_UNSUPPORTED_INVERSE, "empty inverse")
    _refused(_contribution(1, "service", descriptor=None), hi.REASON_UNSUPPORTED_INVERSE, "None descriptor")
    _refused(_contribution(1, "service", descriptor=[]), hi.REASON_UNSUPPORTED_INVERSE, "non-object descriptor")
    missing_descriptor = _contribution(1, "service")
    missing_descriptor.pop("descriptor")
    _refused(missing_descriptor, hi.REASON_UNSUPPORTED_INVERSE, "missing descriptor")
    check(_plan(_contribution(1, "service", descriptor={})).status == hi.STATUS_READY, "empty service descriptor")
    check(
        _plan(_contribution(1, "listener", descriptor={"event": "x", "listener_id": "y", "extra": 1})).status
        == hi.STATUS_READY,
        "listener descriptor shape is not over-restricted",
    )
    _refused(
        _contribution(1, "child", descriptor={}),
        hi.REASON_UNSUPPORTED_INVERSE, "child missing child_fiber_id",
    )
    _refused(
        _contribution(1, "child", descriptor={"child_fiber_id": CHILD_FIBER_ID, "extra": 1}),
        hi.REASON_UNSUPPORTED_INVERSE, "child descriptor extra key",
    )
    _refused(
        _contribution(1, "child", descriptor={"child_fiber_id": "not-a-uuid"}),
        hi.REASON_UNSUPPORTED_INVERSE, "child_fiber_id invalid",
    )
    _refused(
        _contribution(1, "child", descriptor={"child_fiber_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa".upper()}),
        hi.REASON_UNSUPPORTED_INVERSE, "child_fiber_id uppercase",
    )
    _refused(
        _contribution(1, "child", descriptor={"child_fiber_id": None}),
        hi.REASON_UNSUPPORTED_INVERSE, "child_fiber_id None",
    )

    _refused(
        _contribution(1, "service", descriptor_digest=DIGEST_D),
        hi.REASON_DESCRIPTOR_DIGEST_MISMATCH, "descriptor digest mismatch",
    )
    _refused(
        _contribution(1, "service", inverse_digest=DIGEST_D),
        hi.REASON_INVERSE_DIGEST_MISMATCH, "inverse digest mismatch",
    )
    _refused(
        _contribution(1, "service", contract_digest=DIGEST_D),
        hi.REASON_CONTRACT_DIGEST_MISMATCH, "contract digest mismatch",
    )
    _refused(
        _contribution(1, "service", descriptor_digest="not-a-digest"),
        hi.REASON_INVALID_CONTRIBUTION, "malformed descriptor digest",
    )
    _refused(
        _contribution(1, "service", inverse_digest="not-a-digest"),
        hi.REASON_INVALID_CONTRIBUTION, "malformed inverse digest",
    )
    _refused(
        _contribution(1, "service", contract_digest="not-a-digest"),
        hi.REASON_INVALID_CONTRIBUTION, "malformed contract digest",
    )
    _refused(
        _contribution(1, "service", descriptor_digest=DIGEST_A.upper()),
        hi.REASON_INVALID_CONTRIBUTION, "uppercase digest refused",
    )
    _refused(
        _contribution(1, "service", contract_version=""),
        hi.REASON_INVALID_CONTRIBUTION, "empty contract version",
    )
    _refused(
        _contribution(1, "service", contract_version=None),
        hi.REASON_INVALID_CONTRIBUTION, "None contract version",
    )
    _refused(
        _contribution(1, "service", contract_version=7),
        hi.REASON_INVALID_CONTRIBUTION, "non-text contract version",
    )

    _refused(
        _contribution(1, "service", fiber_id=OTHER_FIBER_ID),
        hi.REASON_FIBER_MISMATCH, "fiber mismatch",
    )
    _refused(
        _contribution(1, "service", episode_id=OTHER_EPISODE_ID),
        hi.REASON_EPISODE_MISMATCH, "episode mismatch",
    )
    _refused(
        _contribution(1, "service", epoch=2),
        hi.REASON_EPOCH_MISMATCH, "epoch mismatch",
    )
    _refused(
        _contribution(1, "service", contribution_id="not-a-uuid"),
        hi.REASON_INVALID_CONTRIBUTION, "invalid contribution id",
    )
    _refused(
        _contribution(1, "service", fiber_id="not-a-uuid"),
        hi.REASON_INVALID_CONTRIBUTION, "invalid contribution fiber id",
    )
    _refused(
        _contribution(1, "service", episode_id="not-a-uuid"),
        hi.REASON_INVALID_CONTRIBUTION, "invalid contribution episode id",
    )
    _refused(
        _contribution(1, "service", epoch="1"),
        hi.REASON_INVALID_CONTRIBUTION, "invalid contribution epoch",
    )
    _refused(
        _contribution(-1, "service"),
        hi.REASON_INVALID_CONTRIBUTION, "negative seq",
    )
    _refused(
        _contribution(True, "service"),
        hi.REASON_INVALID_CONTRIBUTION, "bool seq",
    )
    _refused(
        _contribution("1", "service"),
        hi.REASON_INVALID_CONTRIBUTION, "text seq",
    )

    duplicate_seq = _plan(_contribution(1, "service"), _contribution(1, "listener"))
    check(duplicate_seq.status == hi.STATUS_REFUSED, "duplicate seq refused")
    check(duplicate_seq.reason == hi.REASON_DUPLICATE_SEQ, "duplicate seq reason")
    check(duplicate_seq.refused.seq == 1, "duplicate seq refusal position")
    check(duplicate_seq.items == (), "duplicate seq contributes no items")

    same_id = str(uuid.uuid4())
    duplicate_id = _plan(
        _contribution(1, "service", contribution_id=same_id),
        _contribution(2, "listener", contribution_id=same_id),
    )
    check(duplicate_id.status == hi.STATUS_REFUSED, "duplicate contribution id refused")
    check(duplicate_id.reason == hi.REASON_DUPLICATE_CONTRIBUTION, "duplicate contribution reason")
    check(duplicate_id.refused.seq == 2, "duplicate contribution refusal at highest seq")
    check(duplicate_id.items == (), "duplicate contribution contributes no items")

    not_record = _plan("not-a-contribution")
    check(not_record.status == hi.STATUS_REFUSED, "non-record contribution refused")
    check(not_record.reason == hi.REASON_INVALID_CONTRIBUTION, "non-record contribution reason")
    check(not_record.refused.seq is None, "non-record contribution has no seq")

    for bad in (None, "contributions", 7, b"bytes"):
        plan = hi.plan_inverse(_episode(), bad, [])
        check(plan.status == hi.STATUS_REFUSED, f"invalid contributions {bad!r} refused")
        check(plan.reason == hi.REASON_INVALID_CONTRIBUTIONS, f"invalid contributions {bad!r} reason")


# ---------------------------------------------------------------------------
# Live pins
# ---------------------------------------------------------------------------


def test_live_pins() -> None:
    one = _contribution(1, "service")
    two = _contribution(2, "listener")
    three = _contribution(3, "child")
    pin_two = {"pin_id": PIN_ID_1, "contribution_id": two["contribution_id"]}
    blocked = _plan(one, two, three, pins=[pin_two])
    check(blocked.status == hi.STATUS_BLOCKED, "pin blocks plan")
    check(blocked.reason == hi.REASON_BLOCKED_BY_PIN, "pin block reason")
    check(blocked.blocked_item is not None, "pin block item")
    check(blocked.blocked_item.seq == 2, "pin block item seq")
    check(blocked.blocked_by_pin == (PIN_ID_1,), "pin block ids")
    check(blocked.items[1].status == hi.STATUS_BLOCKED, "blocked item status")
    check(blocked.items[1].blocked_by_pin == (PIN_ID_1,), "blocked item pins")
    check(blocked.items[0].status == hi.STATUS_READY, "higher seq remains ready")
    check(blocked.items[2].status == hi.STATUS_READY, "lower seq remains ready")
    check(len(blocked.items) == 3, "blocked item stays in ordered plan")
    check(blocked.items[0].executable and not blocked.items[1].executable, "executable flags")
    check([item.seq for item in blocked.executable_items] == [3],
          "executable_items stops at the blocked position")
    check(blocked.items[1].blocked is True, "blocked property")
    check(blocked.items[0].blocked is False, "ready item not blocked")

    pin_three = {"pin_id": PIN_ID_2, "contribution_id": three["contribution_id"]}
    top_blocked = _plan(one, two, three, pins=[pin_three])
    check(top_blocked.status == hi.STATUS_BLOCKED, "highest seq pin blocks")
    check(top_blocked.blocked_item.seq == 3, "highest seq blocked first")
    check(top_blocked.blocked_by_pin == (PIN_ID_2,), "highest seq pin id")

    pin_one = {"pin_id": PIN_ID_1, "contribution_id": one["contribution_id"]}
    bottom_blocked = _plan(one, two, three, pins=[pin_one])
    check(bottom_blocked.status == hi.STATUS_BLOCKED, "lowest seq pin blocks")
    check(bottom_blocked.blocked_item.seq == 1, "lowest seq blocked item")
    check(bottom_blocked.items[0].status == hi.STATUS_READY, "items before low pin ready")
    check(bottom_blocked.items[1].status == hi.STATUS_READY, "second item before low pin ready")

    other_pin = {"pin_id": PIN_ID_1, "contribution_id": str(uuid.uuid4())}
    check(_plan(one, two, three, pins=[other_pin]).status == hi.STATUS_READY, "unrelated pin ignored")

    released_pin = {
        "pin_id": PIN_ID_1, "contribution_id": two["contribution_id"],
        "released_at": "2026-12-27T00:00:00Z",
    }
    check(_plan(one, two, three, pins=[released_pin]).status == hi.STATUS_READY, "released pin ignored")

    two_pins = [
        {"pin_id": PIN_ID_1, "contribution_id": two["contribution_id"]},
        {"pin_id": PIN_ID_2, "contribution_id": two["contribution_id"]},
    ]
    multi = _plan(one, two, three, pins=two_pins)
    check(multi.blocked_by_pin == (PIN_ID_1, PIN_ID_2), "multiple pins collected")
    check(multi.items[1].blocked_by_pin == (PIN_ID_1, PIN_ID_2), "item carries multiple pins")

    object_pin = SimpleNamespace(pin_id=PIN_ID_1, contribution_id=two["contribution_id"], released_at=None)
    check(_plan(one, two, three, pins=[object_pin]).status == hi.STATUS_BLOCKED, "object pin blocks")

    string_pin = _plan(one, two, three, pins=[two["contribution_id"]])
    check(string_pin.status == hi.STATUS_BLOCKED, "string pin contribution id blocks")
    check(string_pin.blocked_by_pin == (two["contribution_id"],), "string pin fallback id")

    single_pin = _plan(one, two, three, pins=pin_two)
    check(single_pin.status == hi.STATUS_BLOCKED, "single pin mapping accepted")

    no_pin_id = {"contribution_id": two["contribution_id"]}
    fallback = _plan(one, two, three, pins=[no_pin_id])
    check(fallback.status == hi.STATUS_BLOCKED, "pin without id still blocks")
    check(fallback.blocked_by_pin == (two["contribution_id"],), "pin id falls back to contribution id")

    id_alias = {"id": PIN_ID_1, "contribution_id": two["contribution_id"]}
    check(_plan(one, two, three, pins=[id_alias]).blocked_by_pin == (PIN_ID_1,), "pin id alias")

    bad_pin = _plan(one, pins=[{"pin_id": PIN_ID_1, "contribution_id": "not-a-uuid"}])
    check(bad_pin.status == hi.STATUS_REFUSED, "invalid pin contribution refused")
    check(bad_pin.reason == hi.REASON_INVALID_PIN, "invalid pin reason")
    missing_pin_contribution = _plan(one, pins=[{"pin_id": PIN_ID_1}])
    check(missing_pin_contribution.status == hi.STATUS_REFUSED, "pin missing contribution refused")
    check(missing_pin_contribution.reason == hi.REASON_INVALID_PIN, "pin missing contribution reason")
    bad_pin_id = _plan(one, pins=[{"pin_id": 7, "contribution_id": one["contribution_id"]}])
    check(bad_pin_id.status == hi.STATUS_REFUSED, "invalid pin id refused")
    bad_pins_collection = hi.plan_inverse(_episode(), [one], b"bytes")
    check(bad_pins_collection.status == hi.STATUS_REFUSED, "byte pin collection refused")
    check(bad_pins_collection.reason == hi.REASON_INVALID_PIN, "byte pin collection reason")


# ---------------------------------------------------------------------------
# Event binding normalization during planning
# ---------------------------------------------------------------------------


def test_event_binding_plan() -> None:
    binding = _binding()
    contribution = _contribution(1, "service", event_binding=binding)
    plan = _plan(contribution)
    check(plan.status == hi.STATUS_READY, "valid binding keeps plan ready")
    item = plan.items[0]
    check(isinstance(item.event_binding, hi.InverseEventBinding), "binding normalized")
    check(item.event_binding.harness_attempt_id == binding["harness_attempt_id"], "binding attempt id")
    check(item.event_binding.effect_id == binding["effect_id"], "binding effect id")
    check(item.event_binding.attempt == 1, "binding attempt")
    check(item.event_binding.fence == 0, "binding fence")
    check(item.event_binding.binding_digest == DIGEST_A, "binding digest")
    check(item.event_binding.request_digest == DIGEST_B, "request digest")
    check(item.event_binding.input_digest == DIGEST_C, "input digest")
    check(item.event_binding.origin_effect_id == ORIGIN_EFFECT_ID, "binding origin")
    check(item.origin_effect_id == ORIGIN_EFFECT_ID, "item origin from binding")
    check(item.event_binding.start_expected_entity_seq == 2, "default start seq")
    check(item.event_binding.done_expected_entity_seq == 3, "default done seq")

    contribution_origin = _contribution(1, "service", origin_effect_id=ORIGIN_EFFECT_ID)
    no_binding_plan = _plan(contribution_origin)
    check(no_binding_plan.status == hi.STATUS_READY, "binding is optional for planning")
    check(no_binding_plan.items[0].event_binding is None, "missing binding stays None")
    check(no_binding_plan.items[0].origin_effect_id == ORIGIN_EFFECT_ID, "contribution origin carried")

    binding_without_origin = _binding()
    binding_without_origin.pop("origin_effect_id")
    from_contribution = _plan(_contribution(
        1, "service", origin_effect_id=ORIGIN_EFFECT_ID,
        event_binding=binding_without_origin,
    ))
    check(from_contribution.status == hi.STATUS_READY, "binding inherits contribution origin")
    check(from_contribution.items[0].origin_effect_id == ORIGIN_EFFECT_ID, "inherited origin")

    mismatch = _plan(_contribution(
        1, "service", origin_effect_id=ORIGIN_EFFECT_ID,
        event_binding=_binding(origin_effect_id=OTHER_FIBER_ID),
    ))
    check(mismatch.status == hi.STATUS_REFUSED, "binding origin mismatch refused")
    check(mismatch.reason == hi.REASON_INVALID_EVENT_BINDING, "binding origin mismatch reason")

    with_run = _binding(run_id=RUN_ID, driving_generation=4)
    check(_plan(_contribution(1, event_binding=with_run)).status == hi.STATUS_READY, "run pair accepted")

    external = _binding()
    external.pop("build_id")
    external["external_execution_id"] = "external-exec-1"
    external["external_obligation_id"] = str(uuid.uuid4())
    check(_plan(_contribution(1, event_binding=external)).status == hi.STATUS_READY, "external identity accepted")

    no_build = _binding()
    no_build.pop("build_id")
    _refused(
        _contribution(1, event_binding=no_build),
        hi.REASON_INVALID_EVENT_BINDING, "binding without build/external",
    )
    both = _binding(external_execution_id="external-exec-1", external_obligation_id=str(uuid.uuid4()))
    _refused(
        _contribution(1, event_binding=both),
        hi.REASON_INVALID_EVENT_BINDING, "binding with build and external",
    )
    for key, value, label in (
        ("harness_attempt_id", "not-a-uuid", "bad attempt id"),
        ("effect_id", "not-a-uuid", "bad effect id"),
        ("attempt", 0, "zero attempt"),
        ("attempt", "1", "text attempt"),
        ("fence", -1, "negative fence"),
        ("fence", 2, "fence exceeds attempt"),
        ("binding_digest", "not-a-digest", "bad binding digest"),
        ("request_digest", DIGEST_A.upper(), "uppercase request digest"),
        ("input_digest", "short", "short input digest"),
        ("run_id", RUN_ID, "run without generation"),
        ("driving_generation", 4, "generation without run"),
        ("pin_id", "not-a-uuid", "bad pin id"),
        ("step_execution_id", "not-a-uuid", "bad step id"),
        ("receipt_digest", "not-a-digest", "bad receipt digest"),
        ("response_digest", "not-a-digest", "bad response digest"),
        ("start_expected_entity_seq", 5, "start without done override"),
    ):
        bad_binding = _binding(**{key: value})
        if key == "fence":
            bad_binding["attempt"] = 1
        _refused(
            _contribution(1, event_binding=bad_binding),
            hi.REASON_INVALID_EVENT_BINDING, label,
        )
    custom_seq = _binding(start_expected_entity_seq=5, done_expected_entity_seq=6)
    custom_plan = _plan(_contribution(1, event_binding=custom_seq))
    check(custom_plan.status == hi.STATUS_READY, "custom consecutive seqs accepted")
    check(custom_plan.items[0].event_binding.start_expected_entity_seq == 5, "custom start seq")
    check(custom_plan.items[0].event_binding.done_expected_entity_seq == 6, "custom done seq")
    bad_seq = _binding(start_expected_entity_seq=5, done_expected_entity_seq=7)
    _refused(
        _contribution(1, event_binding=bad_seq),
        hi.REASON_INVALID_EVENT_BINDING, "non-consecutive seqs",
    )
    dataclass_binding = hi.InverseEventBinding(
        harness_attempt_id=ATTEMPT_ID,
        effect_id=INVERSE_EFFECT_ID,
        attempt=1,
        fence=0,
        binding_digest=DIGEST_A,
        request_digest=DIGEST_B,
        input_digest=DIGEST_C,
        origin_effect_id=ORIGIN_EFFECT_ID,
        build_id=BUILD_ID,
    )
    check(_plan(_contribution(1, event_binding=dataclass_binding)).status == hi.STATUS_READY,
          "dataclass binding accepted")
    check(
        _plan(_contribution(1, origin_effect_id="not-a-uuid")).reason == hi.REASON_INVALID_CONTRIBUTION,
        "invalid contribution origin refused",
    )
    check(
        _plan(_contribution(1, event_binding="not-a-binding")).reason == hi.REASON_INVALID_EVENT_BINDING,
        "non-record binding refused",
    )


# ---------------------------------------------------------------------------
# run_inverse: basic execution and request shape
# ---------------------------------------------------------------------------


def _run_plan(*kinds: str, pins: Any = ()) -> tuple[hi.InversePlan, list[dict[str, Any]]]:
    contributions = []
    for index, kind in enumerate(kinds, start=1):
        contributions.append(_with_binding(_contribution(index, kind)))
    plan = _plan(*contributions, pins=pins)
    return plan, contributions


def test_run_basic() -> None:
    plan, contributions = _run_plan("service", "listener", "child")
    ports = FakePorts()
    result = hi.run_inverse(plan, ports)
    check(result.status == hi.RUN_STATUS_COMPLETE, "run complete")
    check(result.ok is True, "run ok")
    check(len(result.completed) == 3, "three completed")
    check(len(result.applied) == 3, "three applied")
    check(len(result.replayed) == 0, "none replayed")
    check(len(result.failed) == 0, "none failed")
    check(len(result.pending) == 0, "none pending")
    check(result.debt_ids == (), "no debt")
    check(result.reason is None, "no failure reason")
    check([item.seq for item in result.completed] == [3, 2, 1], "completed in DESC order")
    check([item.seq for item in ports.applied] == [3, 2, 1], "apply in DESC order")
    check(len(ports.event_requests) == 6, "two events per item")
    check([event["event_kind"] for event in ports.events] == [
        "harness.inverse_started", "harness.inverse_done",
        "harness.inverse_started", "harness.inverse_done",
        "harness.inverse_started", "harness.inverse_done",
    ], "event kind order")
    check([event["expected_entity_seq"] for event in ports.events] == [2, 3, 2, 3, 2, 3],
          "expected entity seq order")
    check(all(event["operation"] == "append" for event in ports.events), "append operation")
    check(all(event["v"] == 1 for event in ports.events), "request version")
    check(all(set(event) == REQUEST_KEYS for event in ports.events), "request keys are closed")
    check(all(canonical_json_bytes(event) == raw for event, raw in zip(ports.events, ports.event_requests)),
          "request bytes are canonical")
    check(all(event["event_kind"] in ("harness.inverse_started", "harness.inverse_done")
              for event in ports.events), "only inverse event kinds")
    started = [event for event in ports.events if event["event_kind"] == "harness.inverse_started"]
    done = [event for event in ports.events if event["event_kind"] == "harness.inverse_done"]
    check(len(started) == 3 and len(done) == 3, "started/done counts")
    check(all(set(event["payload"]) == STARTED_PAYLOAD_REQUIRED for event in started),
          "started payload keys are exact")
    check(all(set(event["payload"]) == DONE_PAYLOAD_REQUIRED for event in done),
          "done payload keys are exact")
    check(all("inverse_digest" in event["payload"] for event in started), "started has inverse digest")
    check(all("inverse_digest" not in event["payload"] for event in done), "done omits inverse digest")
    check(all("result" not in event["payload"] and "audit_only" not in event["payload"]
              for event in started), "started has no result fields")
    check(all(event["payload"]["result"] == "applied" for event in done), "done result applied")
    check(all(event["payload"]["audit_only"] is False for event in done), "done audit_only false")
    check(all("debt_id" not in event["payload"] and "reason_code" not in event["payload"]
              for event in done), "applied done has no debt fields")
    check(all(event["payload"]["request_kind"] == "inverse" for event in ports.events), "request kind inverse")
    check(all(event["payload"]["contribution_seq"] == event["payload"]["contribution_seq"]
              for event in ports.events), "contribution seq present")
    check([event["payload"]["contribution_seq"] for event in started] == [3, 2, 1],
          "started contribution seq DESC")
    check([event["payload"]["contribution_seq"] for event in done] == [3, 2, 1],
          "done contribution seq DESC")
    check([event["payload"]["inverse_op"] for event in started] == [
        "dispose_child", "delete_row", "delete_row",
    ], "started inverse op order")
    check(all(event["payload"]["origin_effect_id"] == ORIGIN_EFFECT_ID for event in ports.events),
          "origin effect in payload")
    check(all(event["payload"]["fiber_id"] == FIBER_ID for event in ports.events), "fiber in payload")
    check(all(event["payload"]["episode_id"] == EPISODE_ID for event in ports.events), "episode in payload")
    check(all(event["payload"]["episode_epoch"] == EPOCH for event in ports.events), "epoch in payload")
    check(all(event["payload"]["binding_digest"] == event["binding_digest"] for event in ports.events),
          "binding digest matches request")
    check(all(event["payload"]["effect_id"] == event["effect_id"] for event in ports.events),
          "effect id matches request")
    check(all(event["payload"]["harness_attempt_id"] == event["harness_attempt_id"]
              for event in ports.events), "attempt id matches request")
    check(all(event["payload"]["build_id"] == BUILD_ID for event in ports.events), "build id in payload")
    check(all("run_id" not in event["payload"] for event in ports.events), "no run id without binding")
    check(all(event["payload"]["attempt"] == 1 for event in ports.events), "attempt in payload")
    check(all(event["payload"]["fence"] == 0 for event in ports.events), "fence in payload")
    check(ports.events[0]["harness_attempt_id"] == contributions[2]["event_binding"]["harness_attempt_id"],
          "first event belongs to highest seq")
    check(ports.events[1]["harness_attempt_id"] == contributions[2]["event_binding"]["harness_attempt_id"],
          "done event belongs to same attempt")
    check(result.completed[0] is plan.items[0], "result reuses plan item objects")
    check(ports.applied[0] is plan.items[0], "apply receives plan item objects")

    empty = _plan()
    empty_ports = FakePorts()
    empty_result = hi.run_inverse(empty, empty_ports)
    check(empty_result.status == hi.RUN_STATUS_NOOP, "empty plan run noop")
    check(empty_result.completed == () and empty_result.pending == (), "empty plan has no items")
    check(empty_ports.calls == [], "empty plan makes no port calls")

    ready_empty = hi.run_inverse(
        {"status": hi.STATUS_READY, "items": (), "reason": None, "episode_id": EPISODE_ID},
        FakePorts(),
    )
    check(ready_empty.status == hi.RUN_STATUS_NOOP, "ready empty mapping is noop")

    single_plan, _ = _run_plan("service")
    mapping_fake = FakePorts()
    mapping_ports = {
        "event_append": mapping_fake.event_append,
        "apply_inverse": mapping_fake.apply_inverse,
        "record_debt": mapping_fake.record_debt,
    }
    single_result = hi.run_inverse(single_plan, mapping_ports)
    check(single_result.status == hi.RUN_STATUS_COMPLETE, "mapping ports accepted")

    manual_item = _item_mapping(single_plan.items[0])
    manual_plan = {"status": hi.STATUS_READY, "items": [manual_item], "reason": None}
    manual_ports = FakePorts()
    manual_result = hi.run_inverse(manual_plan, manual_ports)
    check(manual_result.status == hi.RUN_STATUS_COMPLETE, "manual mapping plan runs")
    check(len(manual_ports.applied) == 1, "manual mapping plan applies")

    sequence_result = hi.run_inverse([manual_item], FakePorts())
    check(sequence_result.status == hi.RUN_STATUS_COMPLETE, "item sequence plan runs")

    run_binding = _with_binding(_contribution(1), run_id=RUN_ID, driving_generation=4, pin_id=PIN_ID_1)
    run_plan = _plan(run_binding)
    run_ports = FakePorts()
    hi.run_inverse(run_plan, run_ports)
    check(all(event["payload"]["run_id"] == RUN_ID for event in run_ports.events), "run id in payload")
    check(all(event["payload"]["driving_generation"] == 4 for event in run_ports.events),
          "driving generation in payload")
    check(all(event["payload"]["pin_id"] == PIN_ID_1 for event in run_ports.events), "pin id in payload")

    ext_full = _binding()
    ext_full.pop("build_id")
    ext_full["external_execution_id"] = "external-exec-1"
    ext_full["external_obligation_id"] = str(uuid.uuid4())
    ext_plan = _plan(_contribution(1, event_binding=ext_full))
    ext_ports = FakePorts()
    hi.run_inverse(ext_plan, ext_ports)
    check(all("build_id" not in event["payload"] for event in ext_ports.events),
          "external profile omits build id")
    check(all(event["payload"]["external_execution_id"] == "external-exec-1"
              for event in ext_ports.events), "external execution id in payload")
    check(all("external_obligation_id" in event["payload"] for event in ext_ports.events),
          "external obligation id in payload")

    optional = _with_binding(
        _contribution(1),
        step_execution_id=STEP_ID,
        receipt_digest=DIGEST_D,
        response_digest=DIGEST_A,
    )
    optional_ports = FakePorts()
    hi.run_inverse(_plan(optional), optional_ports)
    check("step_execution_id" not in optional_ports.events[0]["payload"], "started omits step id")
    check("receipt_digest" not in optional_ports.events[0]["payload"], "started omits receipt digest")
    check("response_digest" not in optional_ports.events[0]["payload"], "started omits response digest")
    check(optional_ports.events[1]["payload"]["step_execution_id"] == STEP_ID, "done carries step id")
    check(optional_ports.events[1]["payload"]["receipt_digest"] == DIGEST_D, "done carries receipt digest")
    check(optional_ports.events[1]["payload"]["response_digest"] == DIGEST_A, "done carries response digest")


# ---------------------------------------------------------------------------
# run_inverse: replay / idempotency
# ---------------------------------------------------------------------------


def test_run_replay() -> None:
    plan, _ = _run_plan("service", "listener")
    ports = FakePorts(responses=[_response("replay")])
    result = hi.run_inverse(plan, ports)
    check(result.status == hi.RUN_STATUS_COMPLETE, "replay-first run completes")
    check(len(result.completed) == 2, "replay-first both completed")
    check(len(result.replayed) == 1, "first item replayed")
    check(len(result.applied) == 1, "only second item applied")
    check(result.completed[0].seq == 2 and result.replayed[0].seq == 2, "highest seq replayed")
    check(len(ports.applied) == 1 and ports.applied[0].seq == 1, "apply skipped for replay item")
    check(len(ports.events) == 3, "replay emits no done event")
    check([event["event_kind"] for event in ports.events] == [
        "harness.inverse_started", "harness.inverse_started", "harness.inverse_done",
    ], "replay event sequence")

    all_replay_plan, _ = _run_plan("service", "listener")
    all_replay = FakePorts(responses=[_response("replay"), _response("replay")])
    all_replay_result = hi.run_inverse(all_replay_plan, all_replay)
    check(all_replay_result.status == hi.RUN_STATUS_COMPLETE, "all replay completes")
    check(len(all_replay_result.replayed) == 2, "all items replayed")
    check(len(all_replay_result.applied) == 0, "all replay applies nothing")
    check(len(all_replay.event_requests) == 2, "all replay writes no done events")
    check(all(event["event_kind"] == "harness.inverse_started" for event in all_replay.events),
          "all replay only started")

    done_replay_plan, _ = _run_plan("service")
    done_replay = FakePorts(responses=[_response("committed"), _response("replay")])
    done_replay_result = hi.run_inverse(done_replay_plan, done_replay)
    check(done_replay_result.status == hi.RUN_STATUS_COMPLETE, "done replay completes")
    check(len(done_replay_result.applied) == 1, "done replay applied once")
    check(len(done_replay_result.replayed) == 1, "done replay recorded")
    check(len(done_replay.event_requests) == 2, "done replay writes no third event")

    shared_seen: set[bytes] = set()
    first_plan, _ = _run_plan("service", "listener", "child")
    first_ports = FakePorts(replay_on_duplicate=True, seen_requests=shared_seen)
    first_result = hi.run_inverse(first_plan, first_ports)
    check(first_result.status == hi.RUN_STATUS_COMPLETE, "first idempotent run completes")
    check(len(first_ports.applied) == 3, "first run applies all")
    check(len(first_ports.events) == 6, "first run writes six events")

    second_ports = FakePorts(replay_on_duplicate=True, seen_requests=shared_seen)
    second_result = hi.run_inverse(first_plan, second_ports)
    check(second_result.status == hi.RUN_STATUS_COMPLETE, "second run completes")
    check(len(second_result.replayed) == 3, "second run replays all")
    check(len(second_result.applied) == 0, "second run applies nothing")
    check(len(second_ports.applied) == 0, "second run calls apply zero times")
    check(len(second_ports.event_requests) == 3, "second run only appends started replays")
    check(all(event["event_kind"] == "harness.inverse_started" for event in second_ports.events),
          "second run writes no done events")
    check(len(shared_seen) == 6, "event store still has six distinct requests")

    byte_replay = FakePorts(responses=[canonical_json_bytes(_response("replay"))])
    byte_result = hi.run_inverse(_run_plan("service")[0], byte_replay)
    check(byte_result.status == hi.RUN_STATUS_COMPLETE, "bytes replay response accepted")
    check(len(byte_result.replayed) == 1, "bytes replay recognized")
    str_replay = FakePorts(responses=[json.dumps(_response("replay"))])
    str_result = hi.run_inverse(_run_plan("service")[0], str_replay)
    check(str_result.status == hi.RUN_STATUS_COMPLETE, "string replay response accepted")
    check(len(str_result.replayed) == 1, "string replay recognized")


# ---------------------------------------------------------------------------
# run_inverse: append errors
# ---------------------------------------------------------------------------


def test_run_event_errors() -> None:
    for disposition, reason in (
        ("conflict", hi.REASON_EVENT_CONFLICT),
        ("stale", hi.REASON_EVENT_STALE),
        ("refused", hi.REASON_EVENT_REFUSED),
    ):
        plan, _ = _run_plan("service", "listener")
        ports = FakePorts(responses=[_response(disposition)])
        result = hi.run_inverse(plan, ports)
        check(result.status == hi.RUN_STATUS_FAILED, f"started {disposition} fails")
        check(result.reason == reason, f"started {disposition} reason")
        check(len(result.completed) == 0, f"started {disposition} no completion")
        check(len(result.applied) == 0, f"started {disposition} no apply")
        check(len(ports.applied) == 0, f"started {disposition} port apply not called")
        check(len(result.failed) == 1, f"started {disposition} failed item")
        check(len(result.pending) == 2, f"started {disposition} pending items")
        check(len(ports.events) == 1, f"started {disposition} one event request")
        check(result.debt_ids == (), f"started {disposition} no debt")

    for disposition, reason in (
        ("conflict", hi.REASON_EVENT_CONFLICT),
        ("stale", hi.REASON_EVENT_STALE),
        ("refused", hi.REASON_EVENT_REFUSED),
    ):
        plan, _ = _run_plan("service", "listener")
        ports = FakePorts(responses=[_response("committed"), _response(disposition)])
        result = hi.run_inverse(plan, ports)
        check(result.status == hi.RUN_STATUS_FAILED, f"done {disposition} fails")
        check(result.reason == reason, f"done {disposition} reason")
        check(len(result.applied) == 1, f"done {disposition} item applied")
        check(len(result.failed) == 1, f"done {disposition} item failed")
        check(len(result.pending) == 2, f"done {disposition} pending remains")
        check(len(ports.applied) == 1, f"done {disposition} no later apply")
        check(len(ports.events) == 2, f"done {disposition} two events")
        check(result.debt_ids == (), f"done {disposition} no debt")

    bad_responses = (
        None,
        [],
        {"disposition": "bogus"},
        {"v": 2, "disposition": "committed"},
        {"v": 1, "disposition": "committed", "reason": 7},
        b"not-json",
        "not-json",
        {"no": "disposition"},
        {"disposition": []},
    )
    for index, response in enumerate(bad_responses):
        plan, _ = _run_plan("service")
        ports = FakePorts(responses=[response])
        result = hi.run_inverse(plan, ports)
        check(result.status == hi.RUN_STATUS_FAILED, f"invalid response {index} fails")
        check(result.reason == hi.REASON_INVALID_EVENT_RESPONSE, f"invalid response {index} reason")
        check(len(result.applied) == 0, f"invalid response {index} no apply")
        check(len(ports.events) == 1, f"invalid response {index} event request recorded")

    plan, _ = _run_plan("service", "listener")
    exception_ports = FakePorts(event_exception=RuntimeError("append exploded"))
    exception_result = hi.run_inverse(plan, exception_ports)
    check(exception_result.status == hi.RUN_STATUS_FAILED, "append exception fails")
    check(exception_result.reason == hi.REASON_EVENT_APPEND_FAILED, "append exception reason")
    check(len(exception_result.failed) == 1, "append exception failed item")
    check(len(exception_result.pending) == 2, "append exception pending")
    check(len(exception_ports.applied) == 0, "append exception no apply")

    for response in ({"v": 1, "disposition": "committed"}, json.dumps({"disposition": "committed"}),
                     canonical_json_bytes({"v": 1, "disposition": "committed"})):
        ports = FakePorts(responses=[response])
        result = hi.run_inverse(_run_plan("service")[0], ports)
        check(result.status == hi.RUN_STATUS_COMPLETE, f"response form {type(response).__name__} accepted")


# ---------------------------------------------------------------------------
# run_inverse: apply / postcondition / debt failures
# ---------------------------------------------------------------------------


def test_run_apply_failures() -> None:
    plan, _ = _run_plan("service", "listener")
    ports = FakePorts(apply_results=[False])
    result = hi.run_inverse(plan, ports)
    check(result.status == hi.RUN_STATUS_FAILED, "apply false fails")
    check(result.reason == hi.REASON_POSTCONDITION_FAILED, "apply false reason")
    check(result.completed == (), "apply false no completion")
    check(result.applied == (), "apply false no applied")
    check(len(result.failed) == 1 and result.failed[0].seq == 2, "apply false failed item")
    check(len(result.pending) == 2, "apply false pending items")
    check(result.debt_ids == (DEBT_ID,), "apply false debt id")
    check(len(ports.debts) == 1, "apply false debt recorded")
    check(ports.debts[0][1] == hi.REASON_POSTCONDITION_FAILED, "apply false debt reason")
    check(len(ports.applied) == 1, "apply false only first item applied")
    check(len(ports.events) == 2, "apply false started + failed done")
    failed_event = ports.events[1]
    check(failed_event["event_kind"] == "harness.inverse_done", "failed event kind")
    check(failed_event["payload"]["result"] == "failed", "failed event result")
    check(failed_event["payload"]["audit_only"] is False, "failed event audit_only")
    check(failed_event["payload"]["reason_code"] == "inverse_failed", "failed event reason code")
    check(failed_event["payload"]["debt_id"] == DEBT_ID, "failed event debt id")
    check("inverse_digest" not in failed_event["payload"], "failed event omits inverse digest")
    check([call[0] for call in ports.calls] == ["event", "apply", "debt", "event"],
          "failure call order is event/apply/debt/event")

    raised_plan, _ = _run_plan("service")
    raised_ports = FakePorts(apply_exception=RuntimeError("writer broke"))
    raised_result = hi.run_inverse(raised_plan, raised_ports)
    check(raised_result.status == hi.RUN_STATUS_FAILED, "apply exception fails")
    check(raised_result.reason == hi.REASON_APPLY_FAILED, "apply exception reason")
    check("RuntimeError" in raised_result.detail, "apply exception detail")
    check(raised_ports.debts[0][1] == hi.REASON_APPLY_FAILED, "apply exception debt reason")
    check(raised_ports.events[1]["payload"]["result"] == "failed", "apply exception failed event")

    for value in (None, 1, 0, "true", "yes", [1], {"postcondition_ok": True}):
        ports = FakePorts(apply_results=[value])
        result = hi.run_inverse(_run_plan("service")[0], ports)
        check(result.status == hi.RUN_STATUS_FAILED, f"apply result {value!r} fails")
        check(result.reason == hi.REASON_POSTCONDITION_FAILED, f"apply result {value!r} reason")
        check(len(ports.debts) == 1, f"apply result {value!r} debt recorded")

    mapping_debt = FakePorts(apply_results=[False], debt_results=[{"debt_id": OTHER_DEBT_ID}])
    mapping_result = hi.run_inverse(_run_plan("service")[0], mapping_debt)
    check(mapping_result.debt_ids == (OTHER_DEBT_ID,), "mapping debt id accepted")
    check(mapping_debt.events[1]["payload"]["debt_id"] == OTHER_DEBT_ID, "mapping debt id used")

    object_debt = FakePorts(apply_results=[False], debt_results=[SimpleNamespace(debt_id=OTHER_DEBT_ID)])
    object_result = hi.run_inverse(_run_plan("service")[0], object_debt)
    check(object_result.debt_ids == (OTHER_DEBT_ID,), "object debt id accepted")

    tuple_debt = FakePorts(apply_results=[False], debt_results=[(OTHER_DEBT_ID,)])
    tuple_result = hi.run_inverse(_run_plan("service")[0], tuple_debt)
    check(tuple_result.debt_ids == (OTHER_DEBT_ID,), "tuple debt id accepted")

    no_debt = FakePorts(apply_results=[False], debt_results=[None])
    no_debt_result = hi.run_inverse(_run_plan("service")[0], no_debt)
    check(no_debt_result.status == hi.RUN_STATUS_FAILED, "missing debt id fails")
    check(no_debt_result.reason == hi.REASON_DEBT_ID_MISSING, "missing debt id reason")
    check(len(no_debt.events) == 1, "missing debt id writes no failed event")
    check(len(no_debt.debts) == 1, "missing debt id still called record_debt")

    bad_debt = FakePorts(apply_results=[False], debt_results=["not-a-uuid"])
    bad_debt_result = hi.run_inverse(_run_plan("service")[0], bad_debt)
    check(bad_debt_result.status == hi.RUN_STATUS_FAILED, "invalid debt id fails")
    check(bad_debt_result.reason == hi.REASON_INVALID_DEBT_ID, "invalid debt id reason")
    check(len(bad_debt.events) == 1, "invalid debt id writes no failed event")

    missing_mapping = FakePorts(apply_results=[False], debt_results=[{"reason": "x"}])
    missing_mapping_result = hi.run_inverse(_run_plan("service")[0], missing_mapping)
    check(missing_mapping_result.reason == hi.REASON_DEBT_ID_MISSING, "debt mapping without id")
    check(len(missing_mapping.events) == 1, "debt mapping without id writes no failed event")

    debt_raise = FakePorts(apply_results=[False], debt_exception=RuntimeError("debt writer broke"))
    debt_raise_result = hi.run_inverse(_run_plan("service")[0], debt_raise)
    check(debt_raise_result.status == hi.RUN_STATUS_FAILED, "debt exception fails")
    check(debt_raise_result.reason == hi.REASON_DEBT_RECORD_FAILED, "debt exception reason")
    check(len(debt_raise.events) == 1, "debt exception writes no failed event")
    check(len(debt_raise.debts) == 1, "debt exception recorded call")

    failed_append_conflict = FakePorts(
        apply_results=[False], responses=[_response("committed"), _response("conflict")],
    )
    failed_append_result = hi.run_inverse(_run_plan("service")[0], failed_append_conflict)
    check(failed_append_result.status == hi.RUN_STATUS_FAILED, "failed-event conflict fails")
    check(failed_append_result.reason == hi.REASON_EVENT_CONFLICT, "failed-event conflict reason")
    check(failed_append_result.debt_ids == (DEBT_ID,), "failed-event conflict keeps debt id")
    check(len(failed_append_conflict.events) == 2, "failed-event conflict wrote two requests")

    failed_append_exception = FakePorts(
        apply_results=[False], event_exception=[None, RuntimeError("append died")],
    )
    failed_append_exc_result = hi.run_inverse(_run_plan("service")[0], failed_append_exception)
    check(failed_append_exc_result.status == hi.RUN_STATUS_FAILED, "failed-event exception fails")
    check(failed_append_exc_result.reason == hi.REASON_EVENT_APPEND_FAILED,
          "failed-event exception reason")
    check(failed_append_exc_result.debt_ids == (DEBT_ID,), "failed-event exception keeps debt id")

    two_plan, _ = _run_plan("service", "listener")
    second_fail = FakePorts(apply_results=[True, False])
    second_fail_result = hi.run_inverse(two_plan, second_fail)
    check(second_fail_result.status == hi.RUN_STATUS_FAILED, "second item failure")
    check(len(second_fail_result.completed) == 1, "first item completed before second failure")
    check(len(second_fail_result.failed) == 1, "second item failed")
    check(len(second_fail_result.pending) == 1, "second item pending")
    check(second_fail_result.failed[0].seq == 1, "second item is lower seq")
    check(len(second_fail.debts) == 1, "one debt for second failure")


# ---------------------------------------------------------------------------
# run_inverse: blocked / refused / invalid plans
# ---------------------------------------------------------------------------


def test_run_blocked_refused() -> None:
    contributions = [
        _with_binding(_contribution(1, "service")),
        _with_binding(_contribution(2, "listener")),
        _with_binding(_contribution(3, "child")),
    ]
    pin_two = {"pin_id": PIN_ID_1, "contribution_id": contributions[1]["contribution_id"]}
    plan = _plan(*contributions, pins=[pin_two])
    ports = FakePorts()
    result = hi.run_inverse(plan, ports)
    check(result.status == hi.RUN_STATUS_BLOCKED, "blocked plan run blocked")
    check(result.reason == hi.REASON_BLOCKED_BY_PIN, "blocked run reason")
    check(result.blocked_by_pin == (PIN_ID_1,), "blocked run pin ids")
    check(len(result.completed) == 1, "blocked run completed prefix")
    check(result.completed[0].seq == 3, "blocked run completed highest seq")
    check(len(result.pending) == 2, "blocked run pending includes blocked and lower")
    check([item.seq for item in result.pending] == [2, 1], "blocked run pending order")
    check(len(ports.applied) == 1, "blocked run applies only prefix")
    check(len(ports.events) == 2, "blocked run only prefix events")

    pin_three = {"pin_id": PIN_ID_2, "contribution_id": contributions[2]["contribution_id"]}
    top_plan = _plan(*contributions, pins=[pin_three])
    top_ports = FakePorts()
    top_result = hi.run_inverse(top_plan, top_ports)
    check(top_result.status == hi.RUN_STATUS_BLOCKED, "top pin blocked")
    check(top_result.completed == (), "top pin applies nothing")
    check(len(top_result.pending) == 3, "top pin pending all")
    check(top_ports.events == [], "top pin writes no events")

    pin_one = {"pin_id": PIN_ID_1, "contribution_id": contributions[0]["contribution_id"]}
    bottom_plan = _plan(*contributions, pins=[pin_one])
    bottom_ports = FakePorts()
    bottom_result = hi.run_inverse(bottom_plan, bottom_ports)
    check(bottom_result.status == hi.RUN_STATUS_BLOCKED, "bottom pin blocked")
    check(len(bottom_result.completed) == 2, "bottom pin prefix completed")
    check(len(bottom_result.pending) == 1, "bottom pin pending lowest")
    check([item.seq for item in bottom_result.completed] == [3, 2], "bottom pin prefix order")
    check(len(bottom_ports.applied) == 2, "bottom pin applies prefix only")

    manual_item = _item_mapping(_run_plan("service")[0].items[0])
    refused_contributions = [
        _with_binding(_contribution(1, "service")),
        _contribution(2, "cell"),
        _with_binding(_contribution(3, "listener")),
    ]
    refused_plan = _plan(*refused_contributions)
    check(refused_plan.status == hi.STATUS_REFUSED, "refused plan status")
    check(refused_plan.refused.seq == 2, "refused plan position")
    check([item.seq for item in refused_plan.executable_items] == [3],
          "executable_items stops before the refused position")
    refused_ports = FakePorts()
    refused_result = hi.run_inverse(refused_plan, refused_ports)
    check(refused_result.status == hi.RUN_STATUS_REFUSED, "refused plan run stops refused")
    check(refused_result.reason == hi.REASON_UNSUPPORTED_INVERSE, "refused plan run reason")
    check(len(refused_result.completed) == 1, "refused plan executes higher prefix")
    check(refused_result.completed[0].seq == 3, "refused plan prefix seq")
    check(len(refused_result.pending) == 1, "refused plan leaves lower pending")
    check(refused_result.pending[0].seq == 1, "refused plan pending seq")
    check(len(refused_ports.applied) == 1, "refused plan applies only prefix")

    top_refused = _plan(_contribution(1, "service"), _contribution(2, "cell"))
    top_refused_ports = FakePorts()
    top_refused_result = hi.run_inverse(top_refused, top_refused_ports)
    check(top_refused_result.status == hi.RUN_STATUS_REFUSED, "top refused stops immediately")
    check(top_refused_result.completed == (), "top refused no completion")
    check(len(top_refused_result.pending) == 1, "top refused pending lower item")
    check(top_refused_ports.events == [], "top refused writes no events")

    nonclosing = _plan(_with_binding(_contribution(1, "service")), episode=_episode(state="active"))
    nonclosing_ports = FakePorts()
    nonclosing_result = hi.run_inverse(nonclosing, nonclosing_ports)
    check(nonclosing_result.status == hi.RUN_STATUS_REFUSED, "non-closing run refused")
    check(nonclosing_result.reason == hi.REASON_EPISODE_NOT_CLOSING, "non-closing run reason")
    check(nonclosing_ports.calls == [], "non-closing run makes no calls")

    no_binding_plan = _plan(_contribution(1, "service"))
    no_binding_ports = FakePorts()
    no_binding_result = hi.run_inverse(no_binding_plan, no_binding_ports)
    check(no_binding_result.status == hi.RUN_STATUS_FAILED, "missing binding fails run")
    check(no_binding_result.reason == hi.REASON_MISSING_EVENT_BINDING, "missing binding reason")
    check(no_binding_ports.events == [], "missing binding writes no events")
    check(no_binding_ports.applied == [], "missing binding applies nothing")
    check(len(no_binding_result.failed) == 1, "missing binding failed item")

    invalid_binding_plan = _plan(_contribution(1, event_binding="bad"))
    check(invalid_binding_plan.status == hi.STATUS_REFUSED, "invalid binding refused at plan")
    manual_invalid_binding = hi.InversePlan(
        episode_id=EPISODE_ID,
        status=hi.STATUS_READY,
        reason=None,
        items=(hi.InverseItem(
            seq=1,
            contribution_id=hi.plan_inverse(_episode(), [_contribution(1)], []).items[0].contribution_id,
            kind="service",
            op="delete_row",
            inverse_digest=DIGEST_A,
            fiber_id=FIBER_ID,
            episode_id=EPISODE_ID,
            episode_epoch=EPOCH,
            origin_effect_id=ORIGIN_EFFECT_ID,
            event_binding="bad",
        ),),
    )
    manual_invalid_ports = FakePorts()
    manual_invalid_result = hi.run_inverse(manual_invalid_binding, manual_invalid_ports)
    check(manual_invalid_result.status == hi.RUN_STATUS_FAILED, "manual invalid binding fails")
    check(manual_invalid_result.reason == hi.REASON_INVALID_EVENT_BINDING, "manual invalid binding reason")
    check(manual_invalid_ports.events == [], "manual invalid binding writes no events")

    no_origin_binding = _binding()
    no_origin_binding.pop("origin_effect_id")
    no_origin_plan = _plan(_contribution(1, event_binding=no_origin_binding))
    check(no_origin_plan.status == hi.STATUS_READY, "binding without origin is planned")
    no_origin_ports = FakePorts()
    no_origin_result = hi.run_inverse(no_origin_plan, no_origin_ports)
    check(no_origin_result.status == hi.RUN_STATUS_FAILED, "missing origin fails run")
    check(no_origin_result.reason == hi.REASON_MISSING_ORIGIN_EFFECT, "missing origin reason")
    check(no_origin_ports.events == [], "missing origin writes no events")

    epoch_zero = _plan(_with_binding(_contribution(1, epoch=0)), episode=_episode(epoch=0))
    epoch_zero_ports = FakePorts()
    epoch_zero_result = hi.run_inverse(epoch_zero, epoch_zero_ports)
    check(epoch_zero_result.status == hi.RUN_STATUS_FAILED, "epoch zero fails event request")
    check(epoch_zero_result.reason == hi.REASON_INVALID_EPISODE_EPOCH, "epoch zero reason")
    check(epoch_zero_ports.events == [], "epoch zero writes no events")

    good_plan, _ = _run_plan("service")
    for ports_value in (
        None,
        {},
        SimpleNamespace(event_append=lambda request: _response("committed")),
        {"event_append": lambda request: _response("committed"), "apply_inverse": lambda item: True},
        {"event_append": 1, "apply_inverse": lambda item: True, "record_debt": lambda item, reason: DEBT_ID},
    ):
        try:
            hi.run_inverse(good_plan, ports_value)
        except hi.HarnessInverseError as exc:
            check(exc.reason == hi.REASON_INVALID_PORT, "invalid ports reason")
        else:
            raise AssertionError(f"invalid ports accepted: {ports_value!r}")

    # Invalid plan shapes raise HarnessInverseError.
    for bad_plan in (None, "not-a-plan", 7, b"plan", {"status": "bogus", "items": []},
                     {"status": hi.STATUS_READY, "items": "not-a-list"}):
        try:
            hi.run_inverse(bad_plan, FakePorts())
        except hi.HarnessInverseError as exc:
            check(exc.reason == hi.REASON_INVALID_PLAN, "invalid plan reason")
        else:
            raise AssertionError(f"invalid plan accepted: {bad_plan!r}")

    bad_item = dict(manual_item)
    bad_item["kind"] = "child"
    bad_item["op"] = "delete_row"
    bad_item_ports = FakePorts()
    bad_item_result = hi.run_inverse({"status": hi.STATUS_READY, "items": [bad_item]}, bad_item_ports)
    check(bad_item_result.status == hi.RUN_STATUS_FAILED, "kind/op mismatch item fails")
    check(bad_item_result.reason == hi.REASON_INVALID_PLAN_ITEM, "kind/op mismatch reason")
    check(bad_item_ports.events == [], "kind/op mismatch writes no events")

    invalid_seq_item = dict(manual_item)
    invalid_seq_item["seq"] = -1
    invalid_seq_ports = FakePorts()
    invalid_seq_result = hi.run_inverse({"status": hi.STATUS_READY, "items": [invalid_seq_item]}, invalid_seq_ports)
    check(invalid_seq_result.status == hi.RUN_STATUS_FAILED, "invalid seq item fails")
    check(invalid_seq_result.reason == hi.REASON_INVALID_PLAN_ITEM, "invalid seq reason")

    refused_mapping = {
        "status": hi.STATUS_REFUSED,
        "reason": hi.REASON_UNSUPPORTED_INVERSE,
        "items": [manual_item],
        "refused": {"seq": 5, "contribution_id": None, "reason": hi.REASON_UNSUPPORTED_INVERSE},
    }
    refused_mapping_ports = FakePorts()
    refused_mapping_result = hi.run_inverse(refused_mapping, refused_mapping_ports)
    check(refused_mapping_result.status == hi.RUN_STATUS_REFUSED, "mapping refused plan stops")
    check(refused_mapping_result.completed == (), "mapping refused stops before higher item")
    check(refused_mapping_ports.events == [], "mapping refused writes no events")

    refused_no_detail = {
        "status": hi.STATUS_REFUSED,
        "reason": hi.REASON_UNSUPPORTED_INVERSE,
        "items": [manual_item],
    }
    refused_no_detail_ports = FakePorts()
    refused_no_detail_result = hi.run_inverse(refused_no_detail, refused_no_detail_ports)
    check(refused_no_detail_result.status == hi.RUN_STATUS_REFUSED,
          "refused mapping without refused entry stops")
    check(refused_no_detail_ports.events == [], "refused mapping without detail writes no events")

    blocked_no_item = {
        "status": hi.STATUS_BLOCKED,
        "reason": hi.REASON_BLOCKED_BY_PIN,
        "items": [manual_item],
        "blocked_by_pin": [PIN_ID_1],
    }
    blocked_no_item_ports = FakePorts()
    blocked_no_item_result = hi.run_inverse(blocked_no_item, blocked_no_item_ports)
    check(blocked_no_item_result.status == hi.RUN_STATUS_BLOCKED, "blocked plan without item stops")
    check(blocked_no_item_ports.events == [], "blocked plan without item writes no events")
    check(len(blocked_no_item_result.pending) == 1, "blocked plan without item leaves pending")

    unsorted = [manual_item, dict(manual_item, seq=2)]
    try:
        hi.run_inverse({"status": hi.STATUS_READY, "items": unsorted}, FakePorts())
    except hi.HarnessInverseError as exc:
        check(exc.reason == hi.REASON_INVALID_PLAN, "unsorted plan rejected")
    else:
        raise AssertionError("unsorted plan accepted")


# ---------------------------------------------------------------------------
# verify_postcondition
# ---------------------------------------------------------------------------


def _delete_item(**overrides: Any) -> hi.InverseItem:
    plan = _plan(_contribution(1, "service"))
    item = plan.items[0]
    if overrides:
        item = dataclasses.replace(item, **overrides)
    return item


def _child_item(**overrides: Any) -> hi.InverseItem:
    plan = _plan(_contribution(1, "child"))
    item = plan.items[0]
    if overrides:
        item = dataclasses.replace(item, **overrides)
    return item


def test_verify_postcondition() -> None:
    delete_item = _delete_item()
    child_item = _child_item()

    ok = hi.verify_postcondition(delete_item, {"live_pins": [], "contribution_state": "released"})
    check(ok.ok is True and ok.reason is None, "delete_row released ok")
    check(tuple(ok) == (True, None), "PostconditionResult tuple unpacking")
    check(hi.verify_postcondition(delete_item, {"live_pins": [], "state": "withdrawn"}).ok is True,
          "delete_row withdrawn ok")
    check(hi.verify_postcondition(delete_item, {"live_pins": [], "state": "released"}).ok is True,
          "delete_row state alias")
    check(hi.verify_postcondition(delete_item, {"live_pins": [], "state": "active"}).reason
          == hi.POSTCONDITION_NOT_RELEASED, "delete_row active refused")
    check(hi.verify_postcondition(delete_item, {"live_pins": [], "state": "withdrawn_at"}).reason
          == hi.POSTCONDITION_NOT_RELEASED, "delete_row unknown state refused")
    check(hi.verify_postcondition(delete_item, {"live_pins": []}).reason
          == hi.POSTCONDITION_STATE_MISSING, "delete_row missing state")
    check(hi.verify_postcondition(delete_item, {"live_pins": [], "released": True}).ok is True,
          "delete_row released boolean ok")
    check(hi.verify_postcondition(delete_item, {"live_pins": [], "withdrawn": True}).ok is True,
          "delete_row withdrawn boolean ok")
    check(hi.verify_postcondition(delete_item, {"live_pins": [], "released": 1}).reason
          == hi.POSTCONDITION_STATE_MISSING, "delete_row truthy released boolean refused")

    check(hi.verify_postcondition(delete_item, {"live_pins": [PIN_ID_1], "state": "released"}).reason
          == hi.POSTCONDITION_LIVE_PIN_PRESENT, "live pin list blocks")
    check(hi.verify_postcondition(delete_item, {"live_pins": 1, "state": "released"}).reason
          == hi.POSTCONDITION_LIVE_PIN_PRESENT, "live pin count blocks")
    check(hi.verify_postcondition(delete_item, {"live_pins": 0, "state": "released"}).ok is True,
          "zero live pin count ok")
    check(hi.verify_postcondition(delete_item, {"live_pin_ids": [], "state": "released"}).ok is True,
          "empty live pin ids ok")
    check(hi.verify_postcondition(delete_item, {"live_pin_ids": [PIN_ID_1], "state": "released"}).reason
          == hi.POSTCONDITION_LIVE_PIN_PRESENT, "live pin ids block")
    check(hi.verify_postcondition(delete_item, {"live_pin_count": 0, "state": "released"}).ok is True,
          "live pin count field zero")
    check(hi.verify_postcondition(delete_item, {"live_pin_count": 2, "state": "released"}).reason
          == hi.POSTCONDITION_LIVE_PIN_PRESENT, "live pin count field blocks")
    check(hi.verify_postcondition(delete_item, {"state": "released"}).reason
          == hi.POSTCONDITION_LIVE_PINS_UNKNOWN, "missing live pin field unknown")
    check(hi.verify_postcondition(delete_item, {"live_pins": None, "state": "released"}).reason
          == hi.POSTCONDITION_INVALID_SNAPSHOT, "None live pins invalid")
    check(hi.verify_postcondition(delete_item, {"live_pins": True, "state": "released"}).reason
          == hi.POSTCONDITION_INVALID_SNAPSHOT, "bool live pins invalid")
    check(hi.verify_postcondition(delete_item, {"live_pins": -1, "state": "released"}).reason
          == hi.POSTCONDITION_INVALID_SNAPSHOT, "negative live pin count invalid")
    check(hi.verify_postcondition(delete_item, {"live_pins": "none", "state": "released"}).reason
          == hi.POSTCONDITION_INVALID_SNAPSHOT, "string live pins invalid")
    check(hi.verify_postcondition(delete_item, {"live_pins": {}, "state": "released"}).ok is True,
          "empty mapping live pins ok")

    check(hi.verify_postcondition("not-an-item", {"live_pins": [], "state": "released"}).reason
          == hi.POSTCONDITION_INVALID_ITEM, "non-record item invalid")
    check(hi.verify_postcondition({"op": "other"}, {"live_pins": []}).reason
          == hi.POSTCONDITION_UNSUPPORTED_OP, "unsupported op")
    check(hi.verify_postcondition({"op": "delete_row", "kind": "child"}, {"live_pins": []}).reason
          == hi.POSTCONDITION_KIND_OP_MISMATCH, "kind/op mismatch")
    check(hi.verify_postcondition({"op": "delete_row", "kind": "cell"}, {"live_pins": []}).reason
          == hi.POSTCONDITION_KIND_OP_MISMATCH, "unknown kind mismatch")
    check(hi.verify_postcondition(delete_item, "not-a-snapshot").reason
          == hi.POSTCONDITION_INVALID_SNAPSHOT, "non-record snapshot invalid")
    check(hi.verify_postcondition(delete_item, {"live_pins": [], "state": "released",
                                                "contribution_id": str(uuid.uuid4())}).reason
          == hi.POSTCONDITION_CONTRIBUTION_IDENTITY_MISMATCH, "contribution identity mismatch")
    check(hi.verify_postcondition(delete_item, {"live_pins": [], "state": "released",
                                                "contribution_id": delete_item.contribution_id}).ok is True,
          "contribution identity match")
    check(hi.verify_postcondition(delete_item, {"live_pins": [], "state": "released",
                                                "fiber_id": OTHER_FIBER_ID}).reason
          == hi.POSTCONDITION_FIBER_IDENTITY_MISMATCH, "fiber identity mismatch")
    check(hi.verify_postcondition(delete_item, {"live_pins": [], "state": "released",
                                                "episode_id": OTHER_EPISODE_ID}).reason
          == hi.POSTCONDITION_EPISODE_IDENTITY_MISMATCH, "episode identity mismatch")

    child_ok = {
        "live_pins": [], "child_tombstone": True, "child_fiber_id": CHILD_FIBER_ID,
    }
    check(hi.verify_postcondition(child_item, child_ok).ok is True, "child tombstone ok")
    check(hi.verify_postcondition(child_item, {"live_pins": [], "tombstone": True,
                                               "child_fiber_id": CHILD_FIBER_ID}).ok is True,
          "tombstone alias ok")
    check(hi.verify_postcondition(child_item, {"live_pins": [], "child_tombstoned": True,
                                               "child_fiber_id": CHILD_FIBER_ID}).ok is True,
          "child_tombstoned alias ok")
    check(hi.verify_postcondition(child_item, {"live_pins": [], "child_tombstone": False,
                                               "child_fiber_id": CHILD_FIBER_ID}).reason
          == hi.POSTCONDITION_CHILD_TOMBSTONE_MISSING, "child tombstone false")
    check(hi.verify_postcondition(child_item, {"live_pins": [], "child_fiber_id": CHILD_FIBER_ID}).reason
          == hi.POSTCONDITION_CHILD_TOMBSTONE_MISSING, "child tombstone missing")
    check(hi.verify_postcondition(child_item, {"live_pins": [], "child_tombstone": 1,
                                               "child_fiber_id": CHILD_FIBER_ID}).reason
          == hi.POSTCONDITION_CHILD_TOMBSTONE_MISSING, "truthy non-bool tombstone refused")
    check(hi.verify_postcondition(child_item, {"live_pins": [], "child_tombstone": True}).reason
          == hi.POSTCONDITION_CHILD_IDENTITY_MISSING, "child identity missing")
    check(hi.verify_postcondition(child_item, {"live_pins": [], "child_tombstone": True,
                                               "child_fiber_id": str(uuid.uuid4())}).reason
          == hi.POSTCONDITION_CHILD_IDENTITY_MISMATCH, "child identity mismatch")
    check(hi.verify_postcondition(child_item, {"live_pins": [], "child_tombstone": True,
                                               "child_id": CHILD_FIBER_ID}).ok is True,
          "child_id alias ok")
    check(hi.verify_postcondition(child_item, {"live_pins": [PIN_ID_1], "child_tombstone": True,
                                               "child_fiber_id": CHILD_FIBER_ID}).reason
          == hi.POSTCONDITION_LIVE_PIN_PRESENT, "child live pin blocks")
    missing_child = _child_item(child_fiber_id=None)
    check(hi.verify_postcondition(missing_child, {"live_pins": [], "child_tombstone": True,
                                                  "child_fiber_id": CHILD_FIBER_ID}).reason
          == hi.POSTCONDITION_INVALID_ITEM, "child item without child id invalid")
    mapping_item = {
        "op": "delete_row", "kind": "listener",
        "contribution_id": delete_item.contribution_id,
    }
    check(hi.verify_postcondition(mapping_item, {"live_pins": [], "state": "released"}).ok is True,
          "mapping item accepted")
    check(hi.verify_postcondition(child_item, {"live_pins": [], "state": "released"}).reason
          == hi.POSTCONDITION_CHILD_TOMBSTONE_MISSING, "child cannot pass as delete_row")


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------


def main() -> int:
    test_surface()
    test_episode_validation()
    test_ordering_and_ops()
    test_unsupported_refusals()
    test_live_pins()
    test_event_binding_plan()
    test_run_basic()
    test_run_replay()
    test_run_event_errors()
    test_run_apply_failures()
    test_run_blocked_refused()
    test_verify_postcondition()
    if CASES < 180:
        raise AssertionError(f"expected at least 180 cases, got {CASES}")
    print(f"PASS: {CASES} cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
