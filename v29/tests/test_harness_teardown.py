#!/usr/bin/env python3
"""V29 G5H H3-03: teardown, debt port and barrier-readiness unit tests.

Pure unit tests only: no PostgreSQL, no SQL, no provider, no network.  The
coordinator is exercised through fake ports; migration-18-shaped append
requests are decoded and checked without invoking a database.

Run with:

    uv run --frozen python v29/tests/test_harness_teardown.py
"""
from __future__ import annotations

import dataclasses
import json
import sys
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.contracts.envelope import canonical_json_bytes  # noqa: E402
from v29.runtime import harness_teardown as ht  # noqa: E402

CASES = 0

EPISODE_ID = "11111111-1111-4111-8111-111111111111"
FIBER_ID = "22222222-2222-4222-8222-222222222222"
OTHER_EPISODE_ID = "33333333-3333-4333-8333-333333333333"
OTHER_FIBER_ID = "44444444-4444-4444-8444-444444444444"
CONTRIBUTION_ID_1 = "55555555-5555-4555-8555-555555555555"
CONTRIBUTION_ID_2 = "66666666-6666-4666-8666-666666666666"
PIN_ID_1 = "77777777-7777-4777-8777-777777777777"
PIN_ID_2 = "88888888-8888-4888-8888-888888888888"
ATTEMPT_ID = "99999999-9999-4999-8999-999999999999"
EFFECT_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ORIGIN_EFFECT_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
BUILD_ID = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
LOGICAL_ARTIFACT_ID = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
RUN_ID = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
DEBT_ID_1 = "ffffffff-ffff-4fff-8fff-ffffffffffff"
DEBT_ID_2 = "12121212-1212-4121-8121-121212121212"
STEP_ID = "13131313-1313-4131-8131-131313131313"
EXTERNAL_OBLIGATION_ID = "14141414-1414-4141-8141-141414141414"
UPPER_UUID = "AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA"
DIGEST_A = "a" * 64
DIGEST_B = "b" * 64
DIGEST_C = "c" * 64
DIGEST_D = "d" * 64
DIGEST_E = "e" * 64
DIGEST_F = "f" * 64
DIGEST_G = "1" * 64
DIGEST_H = "2" * 64
EPOCH = 1

PREPARED_PAYLOAD_KEYS = frozenset({
    "v", "harness_attempt_id", "effect_id", "request_kind", "fiber_id",
    "episode_id", "episode_epoch", "attempt", "fence", "binding_digest",
    "request_digest", "input_digest", "origin_effect_id", "pin_id",
    "build_id", "profile", "logical_artifact_id", "abi_version",
    "contract_digest", "descriptor_digest", "budget_digest",
    "state_revision",
})
DISPATCHED_PAYLOAD_KEYS = frozenset({
    "v", "harness_attempt_id", "effect_id", "request_kind", "fiber_id",
    "episode_id", "episode_epoch", "attempt", "fence", "binding_digest",
    "request_digest", "input_digest", "origin_effect_id", "pin_id",
    "build_id", "execution_lane",
})
TORN_DOWN_APPLIED_KEYS = frozenset({
    "v", "harness_attempt_id", "effect_id", "request_kind", "fiber_id",
    "episode_id", "episode_epoch", "attempt", "fence", "binding_digest",
    "request_digest", "input_digest", "origin_effect_id", "pin_id",
    "build_id", "result", "audit_only",
})
REQUEST_KEYS = frozenset({
    "v", "operation", "effect_id", "harness_attempt_id",
    "expected_entity_seq", "event_kind", "payload", "binding_digest",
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


def _contribution(**overrides: Any) -> dict[str, Any]:
    contribution = {
        "contribution_id": CONTRIBUTION_ID_1,
        "fiber_id": FIBER_ID,
        "episode_id": EPISODE_ID,
        "epoch": EPOCH,
        "seq": 0,
        "contract_digest": DIGEST_A,
        "descriptor_digest": DIGEST_B,
        "state": "active",
    }
    contribution.update(overrides)
    return contribution


def _pin(**overrides: Any) -> dict[str, Any]:
    pin = {
        "pin_id": PIN_ID_1,
        "fiber_id": FIBER_ID,
        "episode_id": EPISODE_ID,
        "episode_epoch": EPOCH,
        "contract_digest": DIGEST_A,
        "descriptor_digest": DIGEST_B,
        "contribution_id": CONTRIBUTION_ID_1,
    }
    pin.update(overrides)
    return pin


def _binding(**overrides: Any) -> dict[str, Any]:
    binding = {
        "harness_attempt_id": ATTEMPT_ID,
        "effect_id": EFFECT_ID,
        "attempt": 1,
        "fence": 0,
        "binding_digest": DIGEST_C,
        "request_digest": DIGEST_D,
        "input_digest": DIGEST_E,
        "origin_effect_id": ORIGIN_EFFECT_ID,
        "profile": "s1_wasm",
        "logical_artifact_id": LOGICAL_ARTIFACT_ID,
        "abi_version": ht.S1_ABI_VERSION,
        "budget_digest": DIGEST_F,
        "state_revision": 0,
        "build_id": BUILD_ID,
        "execution_lane": "g5",
    }
    binding.update(overrides)
    return binding


def _pin_with_binding(
    pin_id: str = PIN_ID_1,
    contribution_id: str = CONTRIBUTION_ID_1,
    binding: Any = None,
    **overrides: Any,
) -> dict[str, Any]:
    pin = _pin(pin_id=pin_id, contribution_id=contribution_id, **overrides)
    pin["event_binding"] = _binding() if binding is None else binding
    return pin


def _plan_for(
    pins: Any,
    contributions: Any = None,
    episode: Any = None,
) -> ht.TeardownPlan:
    return ht.plan_teardown(
        episode if episode is not None else _episode(),
        pins,
        [_contribution()] if contributions is None else contributions,
    )


def _ready_plan(
    *,
    binding_overrides: Any = None,
    pin_overrides: Any = None,
    contribution_overrides: Any = None,
    episode: Any = None,
) -> ht.TeardownPlan:
    binding = _binding(**(binding_overrides or {}))
    pin = _pin_with_binding(
        binding=binding,
        **(pin_overrides or {}),
    )
    contribution = _contribution(**(contribution_overrides or {}))
    plan = ht.plan_teardown(
        episode if episode is not None else _episode(),
        [pin],
        [contribution],
    )
    assert plan.status == ht.STATUS_READY, plan
    return plan


def _multi_plan(count: int, *, binding_overrides: Any = None) -> ht.TeardownPlan:
    pins: list[dict[str, Any]] = []
    contributions: list[dict[str, Any]] = []
    for index in range(count):
        pin_id = str(uuid.uuid4())
        contribution_id = str(uuid.uuid4())
        binding = _binding(
            harness_attempt_id=str(uuid.uuid4()),
            effect_id=str(uuid.uuid4()),
            **(binding_overrides or {}),
        )
        pin = _pin_with_binding(
            pin_id=pin_id,
            contribution_id=contribution_id,
            binding=binding,
            seq=count - index,
        )
        pins.append(pin)
        contributions.append(_contribution(
            contribution_id=contribution_id,
            seq=index,
        ))
    plan = ht.plan_teardown(_episode(), pins, contributions)
    assert plan.status == ht.STATUS_READY, plan
    return plan


class EventLog:
    """Fake event_append port recording requests and returning scripted replies."""

    def __init__(self, script: Any = None, default: Any = "committed") -> None:
        self.requests: list[bytes] = []
        self.script = list(script or [])
        self.default = default

    def __call__(self, request: bytes) -> Any:
        self.requests.append(request)
        entry = self.script.pop(0) if self.script else self.default
        if isinstance(entry, Exception):
            raise entry
        if isinstance(entry, str) and entry in ht.EVENT_APPEND_DISPOSITIONS:
            return _response(entry)
        return entry

    def decoded(self, index: int) -> dict[str, Any]:
        return json.loads(self.requests[index].decode("utf-8"))

    def kinds(self) -> list[str]:
        return [self.decoded(index)["event_kind"] for index in range(len(self.requests))]


class ApplyFake:
    def __init__(self, script: Any = None, default: Any = True) -> None:
        self.calls: list[Any] = []
        self.script = list(script or [])
        self.default = default

    def __call__(self, item: Any) -> Any:
        self.calls.append(item)
        entry = self.script.pop(0) if self.script else self.default
        if isinstance(entry, Exception):
            raise entry
        return entry


class DebtFake:
    def __init__(self, script: Any = None, default: Any = DEBT_ID_1) -> None:
        self.calls: list[tuple[Any, str]] = []
        self.script = list(script or [])
        self.default = default

    def __call__(self, item: Any, reason: str) -> Any:
        self.calls.append((item, reason))
        entry = self.script.pop(0) if self.script else self.default
        if isinstance(entry, Exception):
            raise entry
        return entry


class DebtPortFake:
    def __init__(self, script: Any = None, default: Any = DEBT_ID_1) -> None:
        self.calls: list[tuple[Any, str]] = []
        self.script = list(script or [])
        self.default = default

    def record(self, item: Any, reason: str) -> Any:
        self.calls.append((item, reason))
        entry = self.script.pop(0) if self.script else self.default
        if isinstance(entry, Exception):
            raise entry
        return entry


def _ports(
    events: Any = None,
    apply: Any = None,
    debt: Any = None,
) -> dict[str, Any]:
    return {
        "event_append": events if events is not None else EventLog(),
        "apply_teardown": apply if apply is not None else ApplyFake(),
        "record_debt": debt if debt is not None else DebtFake(),
    }


# ---------------------------------------------------------------------------
# Surface / purity
# ---------------------------------------------------------------------------


def test_surface() -> None:
    check(ht.STATUS_READY == "ready", "ready status")
    check(ht.STATUS_BLOCKED == "blocked", "blocked status")
    check(ht.STATUS_REFUSED == "refused", "refused status")
    check(ht.STATUS_NOOP == "noop", "noop status")
    check(ht.RUN_STATUS_COMPLETE == "complete", "complete run status")
    check(ht.RUN_STATUS_FAILED == "failed", "failed run status")
    check(ht.RUN_STATUS_NOOP == "noop", "noop run status")
    check(ht.RUN_STATUS_BLOCKED == "blocked", "blocked run status")
    check(ht.RUN_STATUS_REFUSED == "refused", "refused run status")
    check(ht.EVENT_PREPARED == "harness.prepared", "prepared event")
    check(ht.EVENT_DISPATCHED == "harness.dispatched", "dispatched event")
    check(ht.EVENT_TORN_DOWN == "harness.torn_down", "torn_down event")
    check(ht.EVENT_FAILED_REASON_CODE == "teardown_failed", "failed reason code")
    check(ht.DEFAULT_PREPARED_ENTITY_SEQ == 0, "prepared expected seq")
    check(ht.DEFAULT_DISPATCHED_ENTITY_SEQ == 1, "dispatched expected seq")
    check(ht.DEFAULT_TORN_DOWN_ENTITY_SEQ == 2, "torn_down expected seq")
    check(ht.MAX_EVENT_PAYLOAD_BYTES == 65_536, "payload cap")
    check(ht.PROFILE_S1_WASM == "s1_wasm", "s1 profile")
    check(ht.PROFILE_S3_PROCESS == "s3_process", "s3 profile")
    check(ht.PROFILE_ABI_VERSIONS[ht.PROFILE_S1_WASM] == ht.S1_ABI_VERSION, "s1 abi mapping")
    check(ht.PROFILE_ABI_VERSIONS[ht.PROFILE_S3_PROCESS] == ht.S3_ABI_VERSION, "s3 abi mapping")
    check(ht.BLOCKING_DEBT_STATES == frozenset({"open", "reconciling", "accepted_unknown"}), "blocking debt states")
    check(ht.DEBT_STATES == frozenset({"open", "reconciling", "resolved", "accepted_unknown"}), "debt states")
    check(ht.CLEANUP_STATES == frozenset({"clean", "pending", "unknown"}), "cleanup states")
    check(callable(ht.plan_teardown), "plan_teardown callable")
    check(callable(ht.run_teardown), "run_teardown callable")
    check(callable(ht.evaluate_readiness), "evaluate_readiness callable")
    check(isinstance(DebtPortFake(), ht.DebtPort), "DebtPort protocol accepts record")
    check(not isinstance(ApplyFake(), ht.DebtPort), "DebtPort rejects callable-only fake")
    check(ht.DebtPort.__dict__.get("record") is not None, "DebtPort declares record")
    source = Path(ht.__file__).read_text(encoding="utf-8")
    for forbidden in (
        "import psycopg", "from psycopg", "import sqlite3", "from sqlite3",
        "subprocess", "INSERT INTO", "UPDATE v29_cordis", "DELETE FROM",
        "CREATE TABLE", "def record_debt",
    ):
        check(forbidden not in source, f"module has no forbidden token: {forbidden}")
    check("harness_event_append" in source, "module documents the append boundary")
    check("class DebtPort(Protocol)" in source, "DebtPort is a Protocol")
    check("def plan_teardown" in source, "plan_teardown defined")
    check("def run_teardown" in source, "run_teardown defined")
    check("def evaluate_readiness" in source, "evaluate_readiness defined")


# ---------------------------------------------------------------------------
# Episode validation
# ---------------------------------------------------------------------------


def test_episode_validation() -> None:
    for state in ("closing", "closed"):
        plan = _plan_for([_pin()], episode=_episode(state=state))
        check(plan.status == ht.STATUS_READY, f"{state} episode accepted")
        check(plan.episode_id == EPISODE_ID, f"{state} episode id carried")

    for state in ("active", "reloading", "open", "retiring", "Closed"):
        plan = _plan_for([_pin()], episode=_episode(state=state))
        check(plan.status == ht.STATUS_REFUSED, f"{state} episode refused")
        check(plan.reason == ht.REASON_EPISODE_NOT_CLOSING, f"{state} reason")
        check(plan.refused is not None and plan.refused.reason == ht.REASON_EPISODE_NOT_CLOSING,
              f"{state} refusal carried")

    plan = _plan_for([_pin()], episode=_episode(state="closing", closing=False))
    check(plan.status == ht.STATUS_READY, "state wins over closing flag")
    plan = _plan_for([_pin()], episode=_episode(state="active", closed=True))
    check(plan.status == ht.STATUS_REFUSED, "state wins over closed flag")

    base = _episode()
    del base["state"]
    plan = _plan_for([_pin()], episode=base)
    check(plan.status == ht.STATUS_REFUSED, "missing state refused")
    check(plan.reason == ht.REASON_INVALID_EPISODE, "missing state invalid episode")

    for flag in ("closed", "is_closed"):
        plan = _plan_for([_pin()], episode=_episode(state=None, **{flag: True}))
        check(plan.status == ht.STATUS_READY, f"{flag} flag accepted")
    for flag in ("closing", "is_closing", "declared_closing"):
        plan = _plan_for([_pin()], episode=_episode(state=None, **{flag: True}))
        check(plan.status == ht.STATUS_READY, f"{flag} flag accepted")
    plan = _plan_for([_pin()], episode=_episode(state=None, closed_at="2026-12-27T00:00:00Z"))
    check(plan.status == ht.STATUS_READY, "closed_at accepted")
    plan = _plan_for([_pin()], episode=_episode(state=None, closed=False))
    check(plan.status == ht.STATUS_REFUSED, "closed false without state refused")

    for bad in (
        None, "closed", 1, [], {"episode_id": EPISODE_ID},
        _episode(episode_id=None), _episode(episode_id="not-a-uuid"),
        _episode(episode_id=UPPER_UUID),
        _episode(fiber_id=None), _episode(fiber_id="bad"),
        _episode(epoch=-1), _episode(epoch="1"), _episode(epoch=True),
        _episode(state=1),
    ):
        plan = ht.plan_teardown(bad, [_pin()], [_contribution()])
        check(plan.status == ht.STATUS_REFUSED, f"invalid episode refused: {bad!r}")
        check(plan.reason == ht.REASON_INVALID_EPISODE, f"invalid episode reason: {bad!r}")
        check(plan.items == (), "invalid episode has no items")

    plan = _plan_for([_pin()], episode=_episode(episode_id=OTHER_EPISODE_ID))
    check(plan.status == ht.STATUS_REFUSED, "episode id mismatch with pin refused")
    check(plan.refused is not None and plan.refused.reason == ht.REASON_EPISODE_MISMATCH,
          "episode mismatch reason")
    plan = _plan_for([_pin()], episode=_episode(fiber_id=OTHER_FIBER_ID))
    check(plan.refused is not None and plan.refused.reason == ht.REASON_FIBER_MISMATCH,
          "fiber mismatch reason")
    plan = _plan_for([_pin()], episode=_episode(epoch=2))
    check(plan.refused is not None and plan.refused.reason == ht.REASON_EPOCH_MISMATCH,
          "epoch mismatch reason")


# ---------------------------------------------------------------------------
# Pin required / empty collections
# ---------------------------------------------------------------------------


def test_pin_required_and_empty() -> None:
    plan = ht.plan_teardown(_episode(), None, [_contribution()])
    check(plan.status == ht.STATUS_REFUSED, "pins None refused")
    check(plan.reason == ht.REASON_PIN_REQUIRED, "pins None pin_required")
    check(plan.refused is not None and plan.refused.reason == ht.REASON_PIN_REQUIRED,
          "pins None refusal object")

    for pins in (
        "db", ["db"], [{"key": "db"}], {"key": "db"},
        [{"key": "db", "contribution_id": CONTRIBUTION_ID_1}],
        {"db": {"key": "db"}},
    ):
        plan = ht.plan_teardown(_episode(), pins, [_contribution()])
        check(plan.status == ht.STATUS_REFUSED, f"key-only pins refused: {pins!r}")
        check(plan.reason == ht.REASON_PIN_REQUIRED, f"key-only reason: {pins!r}")

    for contributions in ([], None, ()):
        plan = ht.plan_teardown(_episode(), [], contributions)
        check(plan.status == ht.STATUS_NOOP, "empty pins+contributions noop")
        check(plan.items == (), "empty plan no items")
        check(plan.refused is None, "empty plan no refusal")
        check(plan.blocked == (), "empty plan no blocked")
        check(plan.reason is None, "empty plan no reason")

    plan = ht.plan_teardown(_episode(), [], [_contribution()])
    check(plan.status == ht.STATUS_REFUSED, "contributions without pins refused")
    check(plan.reason == ht.REASON_PIN_REQUIRED, "contributions without pins pin_required")

    plan = ht.plan_teardown(_episode(), [_pin()], None)
    check(plan.status == ht.STATUS_REFUSED, "pins without contributions refused")
    check(plan.reason == ht.REASON_MISSING_CONTRIBUTION, "pins without contributions missing")

    plan = ht.plan_teardown(_episode(), 1, [_contribution()])
    check(plan.status == ht.STATUS_REFUSED, "non-collection pins refused")
    check(plan.reason == ht.REASON_INVALID_PINS, "non-collection pins reason")

    plan = ht.plan_teardown(_episode(), [_pin()], "contrib")
    check(plan.status == ht.STATUS_REFUSED, "string contributions refused")
    check(plan.reason == ht.REASON_INVALID_CONTRIBUTIONS, "string contributions reason")

    plan = _plan_for([_pin()], contributions=[_contribution()])
    check(plan.status == ht.STATUS_READY, "single pin+contribution ready")
    check(len(plan.items) == 1, "single item")
    check(plan.refused is None and plan.blocked == (), "ready plan fields")
    check(plan.ready is True, "ready property")
    check(plan.executable_items == plan.items, "executable items")

    # Mapping inputs with identifiers injected from keys.
    plan = ht.plan_teardown(
        _episode(),
        {PIN_ID_1: _pin_without_pin_id()},
        {CONTRIBUTION_ID_1: _contribution_without_id()},
    )
    check(plan.status == ht.STATUS_READY, "mapping inputs inject ids")
    check(plan.items[0].pin_id == PIN_ID_1, "mapping pin id injected")
    check(plan.items[0].contribution_id == CONTRIBUTION_ID_1, "mapping contribution id injected")

    plan = ht.plan_teardown(_episode(), _pin(), _contribution())
    check(plan.status == ht.STATUS_READY, "single record inputs accepted")

    plan = ht.plan_teardown(_episode(), [_pin(id=PIN_ID_1)], [_contribution()])
    check(plan.status == ht.STATUS_READY, "pin id alias accepted")

    plan = ht.plan_teardown(_episode(), [_pin()], [_contribution(contribution_id=None)])
    check(plan.status == ht.STATUS_REFUSED, "missing contribution_id refused")
    check(plan.reason == ht.REASON_INVALID_CONTRIBUTION, "missing contribution_id reason")


def _pin_without_pin_id() -> dict[str, Any]:
    pin = _pin()
    del pin["pin_id"]
    return pin


def _contribution_without_id() -> dict[str, Any]:
    contribution = _contribution()
    del contribution["contribution_id"]
    return contribution


# ---------------------------------------------------------------------------
# Pin / contribution validation and matching
# ---------------------------------------------------------------------------


def test_pin_validation() -> None:
    pin = _pin()
    del pin["pin_id"]
    plan = _plan_for([pin])
    check(plan.status == ht.STATUS_REFUSED, "missing pin_id refused")
    check(plan.reason == ht.REASON_PIN_REQUIRED, "missing pin_id pin_required")

    for field in (
        "fiber_id", "episode_id", "episode_epoch", "contract_digest",
        "descriptor_digest",
    ):
        pin = _pin()
        del pin[field]
        plan = _plan_for([pin])
        check(plan.status == ht.STATUS_REFUSED, f"missing {field} refused")
        check(plan.reason == ht.REASON_INVALID_PIN, f"missing {field} invalid_pin")

    invalid_values = {
        "pin_id": ["not-a-uuid", UPPER_UUID, 1],
        "fiber_id": ["bad", None, 1],
        "episode_id": ["bad", None, 1],
        "episode_epoch": [-1, "1", True, None],
        "contract_digest": ["a" * 63, "A" * 64, None, 1],
        "descriptor_digest": ["b" * 63, "B" * 64, None, 1],
        "contribution_id": ["bad", 1],
        "seq": [-1, "1", True],
        "key": ["", 1, []],
        "origin_effect_id": ["bad", 1],
        "event_binding": ["binding", 1, []],
        "released": ["yes", 1],
        "state": [1],
        "teardown_safe": ["yes", 1],
        "blocked": ["yes", 1],
        "blocked_reason": ["", 1],
        "blocked_by": [1, [1], {"pin": PIN_ID_2}],
        "frozen_descriptor": ["object", 1, []],
        "descriptor": ["object", 1, []],
        "contract_version": ["", 1],
    }
    for field, values in invalid_values.items():
        for value in values:
            pin = _pin(**{field: value})
            plan = _plan_for([pin])
            check(plan.status == ht.STATUS_REFUSED, f"invalid pin {field}={value!r} refused")
            check(plan.reason == ht.REASON_INVALID_PIN, f"invalid pin {field}={value!r} reason")

    for field, value in (
        ("pin_id", UPPER_UUID),
        ("contribution_id", "bad"),
        ("seq", -1),
        ("key", ""),
        ("origin_effect_id", "bad"),
        ("released", "yes"),
        ("teardown_safe", "yes"),
    ):
        pin = _pin(**{field: value})
        plan = _plan_for([pin])
        expected_pin = None if field == "pin_id" else PIN_ID_1
        check(plan.refused is not None and plan.refused.pin_id == expected_pin,
              f"refusal carries pin id for {field}")

    # Aliases accepted.
    for overrides in (
        {"provider_fiber_id": FIBER_ID},
        {"provider_episode_id": EPISODE_ID},
        {"provider_epoch": EPOCH},
        {"id": PIN_ID_1},
    ):
        pin = _pin()
        for name in ("fiber_id", "episode_id", "episode_epoch", "pin_id"):
            if name in overrides:
                pin.pop(name, None)
        if "provider_fiber_id" in overrides:
            pin.pop("fiber_id")
        if "provider_episode_id" in overrides:
            pin.pop("episode_id")
        if "provider_epoch" in overrides:
            pin.pop("episode_epoch")
        if "id" in overrides:
            pin.pop("pin_id")
        pin.update(overrides)
        plan = _plan_for([pin])
        check(plan.status == ht.STATUS_READY, f"alias accepted: {overrides}")

    # Released pin variants.
    for overrides in (
        {"released_at": "2026-12-27T00:00:00Z"},
        {"released": True},
        {"state": "released"},
    ):
        plan = _plan_for([_pin(**overrides)])
        check(plan.status == ht.STATUS_REFUSED, f"released pin refused: {overrides}")
        check(plan.reason == ht.REASON_PIN_RELEASED, f"released pin reason: {overrides}")

    plan = _plan_for([_pin(teardown_safe=False)])
    check(plan.status == ht.STATUS_REFUSED, "non-teardown-safe pin refused")
    check(plan.reason == ht.REASON_NOT_TEARDOWN_SAFE, "non-teardown-safe reason")

    # Frozen descriptor / contract consistency.
    plan = _plan_for([_pin(frozen_descriptor={"a": 1})])
    check(plan.reason == ht.REASON_DESCRIPTOR_DIGEST_MISMATCH, "frozen descriptor digest mismatch")
    plan = _plan_for([_pin(descriptor={"a": 1})])
    check(plan.reason == ht.REASON_DESCRIPTOR_DIGEST_MISMATCH, "pin descriptor digest mismatch")
    plan = _plan_for([_pin(contract_version="contract-v1")])
    check(plan.reason == ht.REASON_CONTRACT_DIGEST_MISMATCH, "pin contract version mismatch")
    contract_digest = canonical_digest_text("contract-v1")
    plan = _plan_for(
        [_pin(contract_version="contract-v1", contract_digest=contract_digest)],
        contributions=[_contribution(contract_digest=contract_digest)],
    )
    check(plan.status == ht.STATUS_READY, "pin contract version consistent")
    descriptor = {"a": 1}
    descriptor_digest = canonical_digest_obj(descriptor)
    plan = _plan_for(
        [_pin(frozen_descriptor=descriptor, descriptor_digest=descriptor_digest)],
        contributions=[_contribution(descriptor_digest=descriptor_digest)],
    )
    check(plan.status == ht.STATUS_READY, "frozen descriptor consistent")
    plan = _plan_for(
        [_pin(descriptor=descriptor, descriptor_digest=descriptor_digest)],
        contributions=[_contribution(descriptor_digest=descriptor_digest)],
    )
    check(plan.status == ht.STATUS_READY, "pin descriptor consistent")

    # Contribution validation.
    bad_contributions = [
        "contrib", 1,
        _contribution(contribution_id="bad"),
        _contribution(contribution_id=UPPER_UUID),
        _contribution(fiber_id="bad"),
        _contribution(episode_id="bad"),
        _contribution(epoch=-1),
        _contribution(epoch="1"),
        _contribution(contract_digest="bad"),
        _contribution(descriptor_digest="bad"),
        _contribution(seq=-1),
        _contribution(seq="1"),
        _contribution(key=""),
        _contribution(key=1),
        _contribution(state="unknown"),
        _contribution(state=1),
        _contribution(released="yes"),
        _contribution(descriptor="not-object"),
        _contribution(descriptor={"a": 1}),
        _contribution(contract_version=""),
        _contribution(contract_version="contract-v1"),
    ]
    for contribution in bad_contributions:
        plan = _plan_for([_pin()], contributions=[contribution])
        check(plan.status == ht.STATUS_REFUSED, f"bad contribution refused: {contribution!r}")
        check(plan.reason in (
            ht.REASON_INVALID_CONTRIBUTION,
            ht.REASON_DESCRIPTOR_DIGEST_MISMATCH,
            ht.REASON_CONTRACT_DIGEST_MISMATCH,
        ), f"bad contribution reason: {plan.reason}")

    plan = _plan_for([_pin()], contributions=[_contribution(fiber_id=OTHER_FIBER_ID)])
    check(plan.reason == ht.REASON_FIBER_MISMATCH, "contribution fiber mismatch")
    plan = _plan_for([_pin()], contributions=[_contribution(episode_id=OTHER_EPISODE_ID)])
    check(plan.reason == ht.REASON_EPISODE_MISMATCH, "contribution episode mismatch")
    plan = _plan_for([_pin()], contributions=[_contribution(epoch=2)])
    check(plan.reason == ht.REASON_EPOCH_MISMATCH, "contribution epoch mismatch")

    # Released contribution variants.
    for overrides in (
        {"released_at": "2026-12-27T00:00:00Z"},
        {"released": True},
        {"state": "released"},
    ):
        plan = _plan_for([_pin()], contributions=[_contribution(**overrides)])
        check(plan.status == ht.STATUS_REFUSED, f"released contribution refused: {overrides}")
        check(plan.reason == ht.REASON_CONTRIBUTION_RELEASED, f"released contribution reason: {overrides}")

    plan = _plan_for([_pin()], contributions=[_contribution(state="withdrawn")])
    check(plan.status == ht.STATUS_READY, "withdrawn contribution still targetable")

    # Matching by contribution_id and by identity fallback.
    plan = _plan_for([_pin(contribution_id=None)], contributions=[_contribution()])
    check(plan.status == ht.STATUS_READY, "identity fallback match")
    check(plan.items[0].contribution_id == CONTRIBUTION_ID_1, "fallback contribution id")

    plan = _plan_for([_pin(contribution_id=None)], contributions=[
        _contribution(contribution_id=CONTRIBUTION_ID_1),
        _contribution(contribution_id=CONTRIBUTION_ID_2),
    ])
    check(plan.status == ht.STATUS_REFUSED, "ambiguous fallback refused")
    check(plan.reason == ht.REASON_AMBIGUOUS_CONTRIBUTION, "ambiguous fallback reason")

    plan = _plan_for([_pin()], contributions=[
        _contribution(),
        _contribution(contribution_id=CONTRIBUTION_ID_2, seq=1, descriptor_digest=DIGEST_G),
    ])
    check(plan.status == ht.STATUS_READY, "extra unpinned contribution ignored")
    check(len(plan.items) == 1, "extra unpinned contribution not item")

    plan = _plan_for([_pin(contribution_id=None)], contributions=[
        _contribution(descriptor_digest=DIGEST_G),
    ])
    check(plan.reason == ht.REASON_MISSING_CONTRIBUTION, "fallback no match missing")

    # Mismatches against a matched contribution.
    for field, value, reason in (
        ("fiber_id", OTHER_FIBER_ID, ht.REASON_FIBER_MISMATCH),
        ("episode_id", OTHER_EPISODE_ID, ht.REASON_EPISODE_MISMATCH),
        ("episode_epoch", 2, ht.REASON_EPOCH_MISMATCH),
        ("contract_digest", DIGEST_G, ht.REASON_CONTRACT_DIGEST_MISMATCH),
        ("descriptor_digest", DIGEST_H, ht.REASON_DESCRIPTOR_DIGEST_MISMATCH),
    ):
        pin = _pin(**{field: value})
        plan = _plan_for([pin])
        check(plan.status == ht.STATUS_REFUSED, f"pin {field} mismatch refused")
        check(plan.reason == reason, f"pin {field} mismatch reason")

    # Duplicates.
    plan = _plan_for([_pin(), _pin()], contributions=[_contribution()])
    check(plan.reason == ht.REASON_DUPLICATE_PIN, "duplicate pin refused")
    plan = _plan_for([_pin()], contributions=[_contribution(), _contribution()])
    check(plan.reason == ht.REASON_DUPLICATE_CONTRIBUTION, "duplicate contribution refused")

    # Consistent descriptor/contract versions on contribution.
    plan = _plan_for(
        [_pin(descriptor_digest=canonical_digest_obj({"a": 1}), contract_digest=canonical_digest_text("cv1"))],
        contributions=[_contribution(
            descriptor={"a": 1},
            descriptor_digest=canonical_digest_obj({"a": 1}),
            contract_version="cv1",
            contract_digest=canonical_digest_text("cv1"),
        )],
    )
    check(plan.status == ht.STATUS_READY, "consistent descriptor/contract accepted")


def canonical_digest_obj(value: Any) -> str:
    from v29.contracts.envelope import canonical_digest
    return canonical_digest(value)


def canonical_digest_text(value: str) -> str:
    from v29.contracts.envelope import canonical_digest
    return canonical_digest(value)


# ---------------------------------------------------------------------------
# Ordering / blocked plans
# ---------------------------------------------------------------------------


def test_ordering_and_blocked() -> None:
    pins = [
        _pin(pin_id=str(uuid.uuid4()), contribution_id=str(uuid.uuid4()), seq=1),
        _pin(pin_id=str(uuid.uuid4()), contribution_id=str(uuid.uuid4()), seq=3),
        _pin(pin_id=str(uuid.uuid4()), contribution_id=str(uuid.uuid4()), seq=2),
    ]
    contributions = [
        _contribution(contribution_id=pin["contribution_id"]) for pin in pins
    ]
    plan = ht.plan_teardown(_episode(), pins, contributions)
    check(plan.status == ht.STATUS_READY, "seq-sorted plan ready")
    check([item.seq for item in plan.items] == [3, 2, 1], "seq DESC order")
    check([item.pin_seq for item in plan.items] == [3, 2, 1], "pin_seq alias")

    pins = [
        _pin(pin_id=str(uuid.uuid4()), contribution_id=str(uuid.uuid4()), seq=2),
        _pin(pin_id=str(uuid.uuid4()), contribution_id=str(uuid.uuid4())),
        _pin(pin_id=str(uuid.uuid4()), contribution_id=str(uuid.uuid4()), seq=5),
        _pin(pin_id=str(uuid.uuid4()), contribution_id=str(uuid.uuid4())),
    ]
    contributions = [
        _contribution(contribution_id=pin["contribution_id"]) for pin in pins
    ]
    plan = ht.plan_teardown(_episode(), pins, contributions)
    check(plan.status == ht.STATUS_READY, "mixed seq plan ready")
    check([item.seq for item in plan.items] == [5, 2, None, None], "seq items first then none")
    check(plan.items[2].pin_id == pins[1]["pin_id"], "no-seq stable order first")
    check(plan.items[3].pin_id == pins[3]["pin_id"], "no-seq stable order second")

    pins = [
        _pin(pin_id=str(uuid.uuid4()), contribution_id=str(uuid.uuid4()), seq=2),
        _pin(pin_id=str(uuid.uuid4()), contribution_id=str(uuid.uuid4()), seq=2),
    ]
    contributions = [
        _contribution(contribution_id=pin["contribution_id"]) for pin in pins
    ]
    plan = ht.plan_teardown(_episode(), pins, contributions)
    check([item.pin_id for item in plan.items] == [pins[0]["pin_id"], pins[1]["pin_id"]],
          "equal seq stable order")

    pins = [
        _pin(pin_id=str(uuid.uuid4()), contribution_id=str(uuid.uuid4())),
        _pin(pin_id=str(uuid.uuid4()), contribution_id=str(uuid.uuid4())),
    ]
    contributions = [
        _contribution(contribution_id=pin["contribution_id"]) for pin in pins
    ]
    plan = ht.plan_teardown(_episode(), pins, contributions)
    check([item.pin_id for item in plan.items] == [pins[0]["pin_id"], pins[1]["pin_id"]],
          "no-seq input order preserved")

    # Blocked pin markers.
    plan = _plan_for([_pin(blocked=True)])
    check(plan.status == ht.STATUS_BLOCKED, "blocked pin plan blocked")
    check(plan.blocked_item is not None, "blocked item present")
    check(plan.items[0].status == ht.STATUS_BLOCKED, "blocked item status")
    check(plan.items[0].executable is False, "blocked item not executable")
    check(plan.executable_items == (), "blocked plan no executable items")
    check(plan.reason == "pin_blocked", "blocked pin default reason")

    plan = _plan_for([_pin(blocked_reason="waiting_for_release")])
    check(plan.status == ht.STATUS_BLOCKED, "blocked reason plan blocked")
    check(plan.reason == "waiting_for_release", "blocked reason carried")

    plan = _plan_for([_pin(blocked_by=[PIN_ID_2])])
    check(plan.status == ht.STATUS_BLOCKED, "blocked_by plan blocked")
    check(plan.items[0].blocked_by == (PIN_ID_2,), "blocked_by carried")
    check(plan.items[0].blocked_reason == "pin_blocked", "blocked_by default reason")

    plan = _plan_for([_pin(blocked_by=PIN_ID_2)])
    check(plan.items[0].blocked_by == (PIN_ID_2,), "blocked_by string accepted")

    pins = [
        _pin(pin_id=str(uuid.uuid4()), contribution_id=str(uuid.uuid4()), seq=2),
        _pin(pin_id=str(uuid.uuid4()), contribution_id=str(uuid.uuid4()), seq=1, blocked=True),
    ]
    contributions = [
        _contribution(contribution_id=pin["contribution_id"]) for pin in pins
    ]
    plan = ht.plan_teardown(_episode(), pins, contributions)
    check(plan.status == ht.STATUS_BLOCKED, "mixed blocked plan blocked")
    check(len(plan.items) == 2, "mixed blocked keeps all items")
    check(len(plan.blocked) == 1, "mixed blocked lists blocked only")
    check(plan.blocked[0].seq == 1, "mixed blocked item seq")

    # Refusal wins over blocked and first refusal wins.
    pins = [
        _pin(pin_id=str(uuid.uuid4()), contribution_id=str(uuid.uuid4()), seq=2, blocked=True),
        _pin(pin_id=str(uuid.uuid4()), contribution_id=str(uuid.uuid4()), seq=1, released=True),
    ]
    contributions = [
        _contribution(contribution_id=pin["contribution_id"]) for pin in pins
    ]
    plan = ht.plan_teardown(_episode(), pins, contributions)
    check(plan.status == ht.STATUS_REFUSED, "refusal wins over blocked")
    check(plan.reason == ht.REASON_PIN_RELEASED, "refusal reason")
    check(len(plan.refusals) == 1, "refusal list carries first")


# ---------------------------------------------------------------------------
# Run: success path
# ---------------------------------------------------------------------------


def test_run_success() -> None:
    plan = _ready_plan()
    events = EventLog()
    apply = ApplyFake()
    debt = DebtFake()
    result = ht.run_teardown(plan, _ports(events, apply, debt))

    check(result.status == ht.RUN_STATUS_COMPLETE, "success status complete")
    check(result.completed == plan.items, "success completed item")
    check(result.applied == plan.items, "success applied item")
    check(result.failed == (), "success no failed")
    check(result.pending == (), "success no pending")
    check(result.debt_ids == (), "success no debt")
    check(result.replayed == (), "success not replayed")
    check(result.reason is None, "success no reason")
    check(result.ok is True, "success ok")
    check(len(events.requests) == 3, "success three appends")
    check(events.kinds() == [ht.EVENT_PREPARED, ht.EVENT_DISPATCHED, ht.EVENT_TORN_DOWN],
          "success event order")
    check(len(apply.calls) == 1 and apply.calls[0] == plan.items[0], "apply called once with item")
    check(debt.calls == [], "record_debt not called on success")

    requests = [events.decoded(index) for index in range(3)]
    for index, request in enumerate(requests):
        check(set(request) == REQUEST_KEYS, f"request {index} closed keys")
        check(request["v"] == 1, f"request {index} version")
        check(request["operation"] == "append", f"request {index} operation")
        check(request["effect_id"] == EFFECT_ID, f"request {index} effect")
        check(request["harness_attempt_id"] == ATTEMPT_ID, f"request {index} attempt")
        check(request["expected_entity_seq"] == index, f"request {index} expected seq")
        check(request["binding_digest"] == DIGEST_C, f"request {index} binding digest")
        check(canonical_json_bytes(request) == events.requests[index],
              f"request {index} canonical bytes")
        payload = request["payload"]
        check(payload["v"] == 1, f"payload {index} version")
        check(payload["request_kind"] == "teardown", f"payload {index} teardown kind")
        check(payload["fiber_id"] == FIBER_ID, f"payload {index} fiber")
        check(payload["episode_id"] == EPISODE_ID, f"payload {index} episode")
        check(payload["episode_epoch"] == EPOCH, f"payload {index} epoch")
        check(payload["origin_effect_id"] == ORIGIN_EFFECT_ID, f"payload {index} origin")
        check(payload["pin_id"] == PIN_ID_1, f"payload {index} pin")
        check(payload["build_id"] == BUILD_ID, f"payload {index} build")
        check("run_id" not in payload, f"payload {index} no run")
        check("inverse_op" not in payload, f"payload {index} no inverse")

    prepared = requests[0]["payload"]
    check(set(prepared) == PREPARED_PAYLOAD_KEYS, "prepared payload closed keys")
    check(prepared["profile"] == "s1_wasm", "prepared profile")
    check(prepared["logical_artifact_id"] == LOGICAL_ARTIFACT_ID, "prepared artifact")
    check(prepared["abi_version"] == ht.S1_ABI_VERSION, "prepared abi")
    check(prepared["contract_digest"] == DIGEST_A, "prepared contract digest")
    check(prepared["descriptor_digest"] == DIGEST_B, "prepared descriptor digest")
    check(prepared["budget_digest"] == DIGEST_F, "prepared budget digest")
    check(prepared["state_revision"] == 0, "prepared state revision")

    dispatched = requests[1]["payload"]
    check(set(dispatched) == DISPATCHED_PAYLOAD_KEYS, "dispatched payload closed keys")
    check(dispatched["execution_lane"] == "g5", "dispatched lane")

    torn_down = requests[2]["payload"]
    check(set(torn_down) == TORN_DOWN_APPLIED_KEYS, "torn_down applied payload closed keys")
    check(torn_down["result"] == "applied", "torn_down applied result")
    check(torn_down["audit_only"] is False, "torn_down audit_only false")
    check("reason_code" not in torn_down, "torn_down applied no reason")
    check("debt_id" not in torn_down, "torn_down applied no debt")

    # Binding comes from pin flattened fields too.
    pin = _pin(
        harness_attempt_id=ATTEMPT_ID,
        effect_id=EFFECT_ID,
        attempt=1,
        fence=0,
        binding_digest=DIGEST_C,
        request_digest=DIGEST_D,
        input_digest=DIGEST_E,
        origin_effect_id=ORIGIN_EFFECT_ID,
        profile="s1_wasm",
        logical_artifact_id=LOGICAL_ARTIFACT_ID,
        abi_version=ht.S1_ABI_VERSION,
        budget_digest=DIGEST_F,
        state_revision=0,
        build_id=BUILD_ID,
        execution_lane="g5",
    )
    plan = ht.plan_teardown(_episode(), [pin], [_contribution()])
    check(plan.status == ht.STATUS_READY, "flattened binding plan ready")
    events = EventLog()
    result = ht.run_teardown(plan, _ports(events, ApplyFake(), DebtFake()))
    check(result.status == ht.RUN_STATUS_COMPLETE, "flattened binding run complete")
    check(len(events.requests) == 3, "flattened binding three events")

    # Origin from the pin fills a binding without origin.
    binding = _binding()
    del binding["origin_effect_id"]
    plan = _ready_plan(
        binding_overrides={"origin_effect_id": None},
        pin_overrides={"origin_effect_id": ORIGIN_EFFECT_ID},
    )
    events = EventLog()
    result = ht.run_teardown(plan, _ports(events, ApplyFake(), DebtFake()))
    check(result.status == ht.RUN_STATUS_COMPLETE, "pin origin fills binding")
    check(events.decoded(0)["payload"]["origin_effect_id"] == ORIGIN_EFFECT_ID,
          "pin origin payload")

    # Dataclass binding.
    dataclass_binding = ht.TeardownEventBinding(**_binding())
    plan = _ready_plan(binding_overrides={})
    plan = ht.plan_teardown(
        _episode(),
        [_pin_with_binding(binding=dataclass_binding)],
        [_contribution()],
    )
    check(plan.status == ht.STATUS_READY, "dataclass binding plan ready")
    result = ht.run_teardown(plan, _ports(EventLog(), ApplyFake(), DebtFake()))
    check(result.status == ht.RUN_STATUS_COMPLETE, "dataclass binding run complete")

    # Multiple items: strict seq DESC order and one attempt per pin.
    plan = _multi_plan(3)
    events = EventLog()
    apply = ApplyFake()
    result = ht.run_teardown(plan, _ports(events, apply, DebtFake()))
    check(result.status == ht.RUN_STATUS_COMPLETE, "multi complete")
    check(len(result.completed) == 3, "multi completed count")
    check(len(apply.calls) == 3, "multi apply count")
    check(len(events.requests) == 9, "multi event count")
    check([item.seq for item in plan.items] == [3, 2, 1], "multi seq order")
    check([item for item in apply.calls] == list(plan.items), "multi apply order")
    for item_index in range(3):
        check(events.decoded(item_index * 3)["event_kind"] == ht.EVENT_PREPARED,
              f"multi item {item_index} prepared")
        check(events.decoded(item_index * 3 + 1)["event_kind"] == ht.EVENT_DISPATCHED,
              f"multi item {item_index} dispatched")
        check(events.decoded(item_index * 3 + 2)["event_kind"] == ht.EVENT_TORN_DOWN,
              f"multi item {item_index} torn_down")

    # s3_process binding.
    s3_binding = _binding(
        profile="s3_process",
        build_id=None,
        logical_artifact_id=DIGEST_G,
        abi_version=ht.S3_ABI_VERSION,
        external_execution_id="exec-1",
        external_obligation_id=EXTERNAL_OBLIGATION_ID,
        execution_lane="v25",
        boundary_digest=DIGEST_H,
    )
    plan = _ready_plan(binding_overrides=s3_binding)
    events = EventLog()
    result = ht.run_teardown(plan, _ports(events, ApplyFake(), DebtFake()))
    check(result.status == ht.RUN_STATUS_COMPLETE, "s3 binding complete")
    prepared = events.decoded(0)["payload"]
    check(prepared["profile"] == "s3_process", "s3 prepared profile")
    check(prepared["logical_artifact_id"] == DIGEST_G, "s3 logical artifact")
    check(prepared["abi_version"] == ht.S3_ABI_VERSION, "s3 abi")
    check("build_id" not in prepared, "s3 no build id")
    check(prepared["external_execution_id"] == "exec-1", "s3 external execution")
    check(prepared["external_obligation_id"] == EXTERNAL_OBLIGATION_ID, "s3 external obligation")
    dispatched = events.decoded(1)["payload"]
    check(dispatched["execution_lane"] == "v25", "s3 lane")
    check(dispatched["boundary_digest"] == DIGEST_H, "s3 boundary digest")

    # Optional run/generation/state/supersedes/audit fields.
    optional_binding = _binding(
        run_id=RUN_ID,
        driving_generation=3,
        state_digest=DIGEST_G,
        supersedes_attempt_id=str(uuid.uuid4()),
        execution_lane="v25",
        boundary_digest=DIGEST_H,
        step_execution_id=STEP_ID,
        receipt_digest=DIGEST_A,
        response_digest=DIGEST_B,
    )
    plan = _ready_plan(binding_overrides=optional_binding)
    events = EventLog()
    result = ht.run_teardown(plan, _ports(events, ApplyFake(), DebtFake()))
    check(result.status == ht.RUN_STATUS_COMPLETE, "optional binding complete")
    prepared = events.decoded(0)["payload"]
    check(prepared["run_id"] == RUN_ID, "optional run id")
    check(prepared["driving_generation"] == 3, "optional generation")
    check(prepared["state_digest"] == DIGEST_G, "optional state digest")
    check("supersedes_attempt_id" in prepared, "optional supersedes")
    dispatched = events.decoded(1)["payload"]
    check(dispatched["boundary_digest"] == DIGEST_H, "optional boundary")
    torn = events.decoded(2)["payload"]
    check(torn["step_execution_id"] == STEP_ID, "optional step id")
    check(torn["receipt_digest"] == DIGEST_A, "optional receipt digest")
    check(torn["response_digest"] == DIGEST_B, "optional response digest")

    # Expected sequence overrides.
    override_binding = _binding(
        prepared_expected_entity_seq=4,
        dispatched_expected_entity_seq=5,
        torn_down_expected_entity_seq=6,
    )
    plan = _ready_plan(binding_overrides=override_binding)
    events = EventLog()
    result = ht.run_teardown(plan, _ports(events, ApplyFake(), DebtFake()))
    check(result.status == ht.RUN_STATUS_COMPLETE, "expected seq override complete")
    check([events.decoded(index)["expected_entity_seq"] for index in range(3)] == [4, 5, 6],
          "expected seq override values")

    # Binding pin_id matching the item is accepted.
    plan = _ready_plan(binding_overrides={"pin_id": PIN_ID_1})
    result = ht.run_teardown(plan, _ports(EventLog(), ApplyFake(), DebtFake()))
    check(result.status == ht.RUN_STATUS_COMPLETE, "binding pin_id match accepted")


# ---------------------------------------------------------------------------
# Run: replay and conflicts
# ---------------------------------------------------------------------------


def test_run_replay() -> None:
    plan = _ready_plan()

    # Prepared replay still proceeds to dispatched and apply.
    events = EventLog(["replay", "committed", "committed"])
    apply = ApplyFake()
    result = ht.run_teardown(plan, _ports(events, apply, DebtFake()))
    check(result.status == ht.RUN_STATUS_COMPLETE, "prepared replay completes")
    check(len(apply.calls) == 1, "prepared replay applies")
    check(result.replayed == plan.items, "prepared replay marks replayed")
    check(len(events.requests) == 3, "prepared replay three appends")

    # Dispatched replay skips apply.
    events = EventLog(["committed", "replay"])
    apply = ApplyFake()
    result = ht.run_teardown(plan, _ports(events, apply, DebtFake()))
    check(result.status == ht.RUN_STATUS_COMPLETE, "dispatched replay completes")
    check(apply.calls == [], "dispatched replay skips apply")
    check(result.replayed == plan.items, "dispatched replay marks replayed")
    check(result.applied == (), "dispatched replay not applied")
    check(result.completed == plan.items, "dispatched replay completed")
    check(len(events.requests) == 2, "dispatched replay two appends")

    # Prepared replay + dispatched replay skips apply.
    events = EventLog(["replay", "replay"])
    apply = ApplyFake()
    result = ht.run_teardown(plan, _ports(events, apply, DebtFake()))
    check(result.status == ht.RUN_STATUS_COMPLETE, "double replay completes")
    check(apply.calls == [], "double replay skips apply")
    check(len(events.requests) == 2, "double replay two appends")

    # torn_down replay after apply.
    events = EventLog(["committed", "committed", "replay"])
    apply = ApplyFake()
    result = ht.run_teardown(plan, _ports(events, apply, DebtFake()))
    check(result.status == ht.RUN_STATUS_COMPLETE, "torn_down replay completes")
    check(len(apply.calls) == 1, "torn_down replay applies once")
    check(result.applied == plan.items, "torn_down replay applied")
    check(result.replayed == plan.items, "torn_down replay replayed")

    # Prepared replay followed by dispatched conflict stops without apply.
    events = EventLog(["replay", "conflict"])
    apply = ApplyFake()
    result = ht.run_teardown(plan, _ports(events, apply, DebtFake()))
    check(result.status == ht.RUN_STATUS_FAILED, "replay then conflict failed")
    check(result.reason == ht.REASON_EVENT_CONFLICT, "replay then conflict reason")
    check(apply.calls == [], "replay then conflict no apply")
    check(result.pending == plan.items, "replay then conflict pending")
    check(len(events.requests) == 2, "replay then conflict two appends")

    # Failed-event replay still reports the failure and debt.
    events = EventLog(["committed", "committed", "replay"])
    apply = ApplyFake([False])
    debt = DebtFake()
    result = ht.run_teardown(plan, _ports(events, apply, debt))
    check(result.status == ht.RUN_STATUS_FAILED, "failed-event replay failed")
    check(result.debt_ids == (DEBT_ID_1,), "failed-event replay debt id")
    check(len(events.requests) == 3, "failed-event replay three appends")
    check(events.decoded(2)["payload"]["result"] == "failed", "failed-event replay result")
    check(events.decoded(2)["payload"]["debt_id"] == DEBT_ID_1, "failed-event replay debt")


# ---------------------------------------------------------------------------
# Run: apply failures and debt port
# ---------------------------------------------------------------------------


def test_run_apply_failures() -> None:
    plan = _ready_plan()

    # False result: debt + failed event.
    events = EventLog()
    apply = ApplyFake([False])
    debt = DebtFake()
    result = ht.run_teardown(plan, _ports(events, apply, debt))
    check(result.status == ht.RUN_STATUS_FAILED, "apply false failed")
    check(result.reason == ht.REASON_POSTCONDITION_FAILED, "apply false reason")
    check(result.failed == plan.items, "apply false item failed")
    check(result.completed == (), "apply false not completed")
    check(result.applied == (), "apply false not applied")
    check(result.pending == plan.items, "apply false pending")
    check(result.debt_ids == (DEBT_ID_1,), "apply false debt id")
    check(len(apply.calls) == 1, "apply false applied once")
    check(len(debt.calls) == 1, "apply false debt recorded once")
    check(debt.calls[0][0] == plan.items[0], "debt item passed")
    check(debt.calls[0][1] == ht.REASON_POSTCONDITION_FAILED, "debt reason passed")
    check(events.kinds() == [
        ht.EVENT_PREPARED, ht.EVENT_DISPATCHED, ht.EVENT_TORN_DOWN,
    ], "apply false event order")
    failed_payload = events.decoded(2)["payload"]
    check(failed_payload["result"] == "failed", "failed event result")
    check(failed_payload["audit_only"] is False, "failed event audit_only")
    check(failed_payload["reason_code"] == ht.EVENT_FAILED_REASON_CODE, "failed event reason code")
    check(failed_payload["debt_id"] == DEBT_ID_1, "failed event debt id")

    # Exception: apply_failed reason.
    events = EventLog()
    debt = DebtFake()
    result = ht.run_teardown(plan, _ports(events, ApplyFake([RuntimeError("boom")]), debt))
    check(result.status == ht.RUN_STATUS_FAILED, "apply exception failed")
    check(result.reason == ht.REASON_APPLY_FAILED, "apply exception reason")
    check(debt.calls[0][1] == ht.REASON_APPLY_FAILED, "apply exception debt reason")
    check(result.debt_ids == (DEBT_ID_1,), "apply exception debt id")
    check("boom" in result.detail, "apply exception detail")

    for value in (None, 1, 0, "yes", [], {}):
        events = EventLog()
        debt = DebtFake()
        result = ht.run_teardown(plan, _ports(events, ApplyFake([value]), debt))
        check(result.status == ht.RUN_STATUS_FAILED, f"apply non-bool {value!r} failed")
        check(result.reason == ht.REASON_POSTCONDITION_FAILED, f"apply non-bool {value!r} reason")
        check(len(debt.calls) == 1, f"apply non-bool {value!r} records debt")

    # Debt id result shapes.
    for debt_result in (
        DEBT_ID_2,
        {"debt_id": DEBT_ID_2},
        {"id": DEBT_ID_2},
        (DEBT_ID_2,),
        [DEBT_ID_2],
    ):
        result = ht.run_teardown(plan, _ports(EventLog(), ApplyFake([False]), DebtFake([debt_result])))
        check(result.debt_ids == (DEBT_ID_2,), f"debt result shape accepted: {debt_result!r}")

    class DebtObject:
        def __init__(self, debt_id: str) -> None:
            self.debt_id = debt_id

    result = ht.run_teardown(plan, _ports(EventLog(), ApplyFake([False]), DebtFake([DebtObject(DEBT_ID_2)])))
    check(result.debt_ids == (DEBT_ID_2,), "debt object attribute accepted")

    # Missing/invalid debt id must not be fabricated.
    for debt_result, reason in (
        (None, ht.REASON_DEBT_ID_MISSING),
        ({}, ht.REASON_DEBT_ID_MISSING),
        ((), ht.REASON_DEBT_ID_MISSING),
        ("not-a-uuid", ht.REASON_INVALID_DEBT_ID),
        (DEBT_ID_1.upper(), ht.REASON_INVALID_DEBT_ID),
        (123, ht.REASON_INVALID_DEBT_ID),
    ):
        events = EventLog()
        debt = DebtFake([debt_result])
        result = ht.run_teardown(plan, _ports(events, ApplyFake([False]), debt))
        check(result.status == ht.RUN_STATUS_FAILED, f"debt result {debt_result!r} failed")
        check(result.debt_ids == (), f"debt result {debt_result!r} no fabricated id")
        check(result.reason == reason, f"debt result {debt_result!r} reason")
        check(len(events.requests) == 2, f"debt result {debt_result!r} no failed event")

    # Debt recorder exception.
    events = EventLog()
    result = ht.run_teardown(plan, _ports(events, ApplyFake([False]), DebtFake([RuntimeError("debt down")])))
    check(result.status == ht.RUN_STATUS_FAILED, "debt exception failed")
    check(result.reason == ht.REASON_DEBT_RECORD_FAILED, "debt exception reason")
    check(result.debt_ids == (), "debt exception no debt id")
    check(len(events.requests) == 2, "debt exception no failed event")

    # Failed-event append conflicts after debt recorded.
    for disposition, reason in (
        ("conflict", ht.REASON_EVENT_CONFLICT),
        ("stale", ht.REASON_EVENT_STALE),
        ("refused", ht.REASON_EVENT_REFUSED),
    ):
        events = EventLog(["committed", "committed", disposition])
        debt = DebtFake()
        result = ht.run_teardown(plan, _ports(events, ApplyFake([False]), debt))
        check(result.status == ht.RUN_STATUS_FAILED, f"failed event {disposition} failed")
        check(result.reason == reason, f"failed event {disposition} reason")
        check(result.debt_ids == (DEBT_ID_1,), f"failed event {disposition} keeps debt")

    # Failed-event append exception/invalid response keeps the debt.
    for entry, reason in (
        (RuntimeError("append down"), ht.REASON_EVENT_APPEND_FAILED),
        ({"disposition": "bogus"}, ht.REASON_INVALID_EVENT_RESPONSE),
        (b"not-json", ht.REASON_INVALID_EVENT_RESPONSE),
    ):
        events = EventLog(["committed", "committed", entry])
        debt = DebtFake()
        result = ht.run_teardown(plan, _ports(events, ApplyFake([False]), debt))
        check(result.status == ht.RUN_STATUS_FAILED, f"failed event bad {entry!r} failed")
        check(result.reason == reason, f"failed event bad {entry!r} reason")
        check(result.debt_ids == (DEBT_ID_1,), f"failed event bad {entry!r} debt")

    # Multiple items: first success, second apply failure stops with pending second.
    plan = _multi_plan(2)
    events = EventLog()
    apply = ApplyFake([True, False])
    debt = DebtFake()
    result = ht.run_teardown(plan, _ports(events, apply, debt))
    check(result.status == ht.RUN_STATUS_FAILED, "multi partial failed")
    check(result.completed == (plan.items[0],), "multi partial completed first")
    check(result.failed == (plan.items[1],), "multi partial failed second")
    check(result.pending == (plan.items[1],), "multi partial pending second")
    check(len(result.debt_ids) == 1, "multi partial one debt")
    check(len(apply.calls) == 2, "multi partial applies twice")
    check(len(events.requests) == 6, "multi partial event count")

    # First item apply failure: second never applied.
    plan = _multi_plan(2)
    apply = ApplyFake([False])
    events = EventLog()
    result = ht.run_teardown(plan, _ports(events, apply, DebtFake()))
    check(result.status == ht.RUN_STATUS_FAILED, "first item failure failed")
    check(len(apply.calls) == 1, "first item failure stops")
    check(result.pending == plan.items, "first item failure pending all")
    check(result.completed == (), "first item failure no completed")

    # DebtPort object as debt port.
    plan = _ready_plan()
    debt_port = DebtPortFake()
    events = EventLog()
    result = ht.run_teardown(plan, {
        "event_append": events,
        "apply_teardown": ApplyFake([False]),
        "debt_port": debt_port,
    })
    check(result.status == ht.RUN_STATUS_FAILED, "DebtPort object failed run")
    check(len(debt_port.calls) == 1, "DebtPort record called")
    check(debt_port.calls[0][1] == ht.REASON_POSTCONDITION_FAILED, "DebtPort reason")
    check(result.debt_ids == (DEBT_ID_1,), "DebtPort debt id")


# ---------------------------------------------------------------------------
# Run: event errors and stop dispositions
# ---------------------------------------------------------------------------


def test_run_event_errors() -> None:
    plan = _ready_plan()

    # conflict / stale / refused stop at prepared.
    for disposition, reason in (
        ("conflict", ht.REASON_EVENT_CONFLICT),
        ("stale", ht.REASON_EVENT_STALE),
        ("refused", ht.REASON_EVENT_REFUSED),
    ):
        events = EventLog([disposition])
        apply = ApplyFake()
        debt = DebtFake()
        result = ht.run_teardown(plan, _ports(events, apply, debt))
        check(result.status == ht.RUN_STATUS_FAILED, f"prepared {disposition} failed")
        check(result.reason == reason, f"prepared {disposition} reason")
        check(apply.calls == [], f"prepared {disposition} no apply")
        check(debt.calls == [], f"prepared {disposition} no debt")
        check(len(events.requests) == 1, f"prepared {disposition} one append")
        check(result.pending == plan.items, f"prepared {disposition} pending")

    # conflict / stale / refused stop at dispatched.
    for disposition, reason in (
        ("conflict", ht.REASON_EVENT_CONFLICT),
        ("stale", ht.REASON_EVENT_STALE),
        ("refused", ht.REASON_EVENT_REFUSED),
    ):
        events = EventLog(["committed", disposition])
        apply = ApplyFake()
        debt = DebtFake()
        result = ht.run_teardown(plan, _ports(events, apply, debt))
        check(result.status == ht.RUN_STATUS_FAILED, f"dispatched {disposition} failed")
        check(result.reason == reason, f"dispatched {disposition} reason")
        check(apply.calls == [], f"dispatched {disposition} no apply")
        check(debt.calls == [], f"dispatched {disposition} no debt")
        check(len(events.requests) == 2, f"dispatched {disposition} two appends")

    # conflict / stale / refused stop at torn_down after apply.
    for disposition, reason in (
        ("conflict", ht.REASON_EVENT_CONFLICT),
        ("stale", ht.REASON_EVENT_STALE),
        ("refused", ht.REASON_EVENT_REFUSED),
    ):
        events = EventLog(["committed", "committed", disposition])
        apply = ApplyFake()
        debt = DebtFake()
        result = ht.run_teardown(plan, _ports(events, apply, debt))
        check(result.status == ht.RUN_STATUS_FAILED, f"torn_down {disposition} failed")
        check(result.reason == reason, f"torn_down {disposition} reason")
        check(len(apply.calls) == 1, f"torn_down {disposition} applied")
        check(result.applied == plan.items, f"torn_down {disposition} applied recorded")
        check(result.failed == plan.items, f"torn_down {disposition} failed item")
        check(result.debt_ids == (), f"torn_down {disposition} no debt")
        check(len(events.requests) == 3, f"torn_down {disposition} three appends")

    # event_append exception at each phase.
    for phase, script in (
        ("prepared", [RuntimeError("append down")]),
        ("dispatched", ["committed", RuntimeError("append down")]),
        ("torn_down", ["committed", "committed", RuntimeError("append down")]),
    ):
        events = EventLog(script)
        apply = ApplyFake()
        debt = DebtFake()
        result = ht.run_teardown(plan, _ports(events, apply, debt))
        check(result.status == ht.RUN_STATUS_FAILED, f"{phase} append exception failed")
        check(result.reason == ht.REASON_EVENT_APPEND_FAILED, f"{phase} append exception reason")
        check(result.debt_ids == (), f"{phase} append exception no debt")
        check(len(events.requests) == len(script), f"{phase} append exception request count")
        if phase == "prepared":
            check(apply.calls == [], "prepared append exception no apply")
        elif phase == "dispatched":
            check(apply.calls == [], "dispatched append exception no apply")
        else:
            check(len(apply.calls) == 1, "torn_down append exception applied")

    # Invalid responses at each phase.
    invalid_responses = (
        None, 1, "not-json", b"not-json", {},
        {"disposition": "bogus"},
        {"v": 2, "disposition": "committed"},
        {"disposition": "committed", "reason": 1},
    )
    for response in invalid_responses:
        events = EventLog([response])
        apply = ApplyFake()
        result = ht.run_teardown(plan, _ports(events, apply, DebtFake()))
        check(result.status == ht.RUN_STATUS_FAILED, f"invalid response {response!r} failed")
        check(result.reason == ht.REASON_INVALID_EVENT_RESPONSE,
              f"invalid response {response!r} reason")
        check(apply.calls == [], f"invalid response {response!r} no apply")

    # Valid bytes / string / mapping responses are accepted.
    for response in (
        canonical_json_bytes(_response("committed")),
        json.dumps(_response("committed")),
        _response("committed"),
    ):
        events = EventLog([response, response, response])
        result = ht.run_teardown(plan, _ports(events, ApplyFake(), DebtFake()))
        check(result.status == ht.RUN_STATUS_COMPLETE, f"response form accepted: {type(response)}")

    # Response with an extra field is accepted.
    extra = _response("committed")
    extra["extra"] = "ignored"
    result = ht.run_teardown(
        plan, _ports(EventLog([extra, extra, extra]), ApplyFake(), DebtFake()),
    )
    check(result.status == ht.RUN_STATUS_COMPLETE, "extra response field accepted")


# ---------------------------------------------------------------------------
# Run: plan/ports validation
# ---------------------------------------------------------------------------


def test_run_plan_and_ports() -> None:
    # Refused / blocked / noop plans never touch ports.
    refused_plan = _plan_for([_pin(released=True)])
    events = EventLog()
    apply = ApplyFake()
    debt = DebtFake()
    result = ht.run_teardown(refused_plan, _ports(events, apply, debt))
    check(result.status == ht.RUN_STATUS_REFUSED, "run refused plan status")
    check(result.reason == ht.REASON_PIN_RELEASED, "run refused plan reason")
    check(result.pending == refused_plan.items, "run refused plan pending")
    check(result.completed == (), "run refused plan completed")
    check(events.requests == [] and apply.calls == [] and debt.calls == [],
          "run refused plan no ports")

    blocked_plan = _plan_for([_pin(blocked=True)])
    events = EventLog()
    apply = ApplyFake()
    debt = DebtFake()
    result = ht.run_teardown(blocked_plan, _ports(events, apply, debt))
    check(result.status == ht.RUN_STATUS_BLOCKED, "run blocked plan status")
    check(result.reason == "pin_blocked", "run blocked plan reason")
    check(result.pending == blocked_plan.items, "run blocked plan pending")
    check(events.requests == [] and apply.calls == [] and debt.calls == [],
          "run blocked plan no ports")

    noop_plan = ht.plan_teardown(_episode(), [], [])
    events = EventLog()
    result = ht.run_teardown(noop_plan, _ports(events, ApplyFake(), DebtFake()))
    check(result.status == ht.RUN_STATUS_NOOP, "run noop plan status")
    check(result.pending == (), "run noop plan pending")
    check(events.requests == [], "run noop plan no events")

    empty_ready = ht.TeardownPlan(episode_id=EPISODE_ID, status=ht.STATUS_READY, items=())
    events = EventLog()
    result = ht.run_teardown(empty_ready, _ports(events, ApplyFake(), DebtFake()))
    check(result.status == ht.RUN_STATUS_NOOP, "run empty ready plan noop")
    check(events.requests == [], "run empty ready plan no events")

    # Mapping and sequence plans accepted.
    plan = _ready_plan()
    mapping_plan = {
        "episode_id": EPISODE_ID,
        "status": ht.STATUS_READY,
        "items": [plan.items[0]],
    }
    events = EventLog()
    result = ht.run_teardown(mapping_plan, _ports(events, ApplyFake(), DebtFake()))
    check(result.status == ht.RUN_STATUS_COMPLETE, "mapping plan run")
    check(len(events.requests) == 3, "mapping plan events")

    events = EventLog()
    result = ht.run_teardown(list(plan.items), _ports(events, ApplyFake(), DebtFake()))
    check(result.status == ht.RUN_STATUS_COMPLETE, "sequence plan run")
    check(len(events.requests) == 3, "sequence plan events")

    mapping_refused = {"status": ht.STATUS_REFUSED, "reason": ht.REASON_PIN_REQUIRED, "items": []}
    result = ht.run_teardown(mapping_refused, _ports(EventLog(), ApplyFake(), DebtFake()))
    check(result.status == ht.RUN_STATUS_REFUSED, "mapping refused synth")
    check(result.refused is not None and result.refused.reason == ht.REASON_PIN_REQUIRED,
          "mapping refused synth reason")

    # Invalid plan shapes raise stable errors.
    for bad_plan, label in (
        ({"status": "bogus", "items": []}, "bad status"),
        ({"status": ht.STATUS_READY, "items": "not-list"}, "string items"),
        ({"status": ht.STATUS_READY, "items": [1]}, "non-record item"),
        ({"status": ht.STATUS_READY, "items": [{"pin_id": PIN_ID_1, "seq": -1}]}, "bad seq"),
        ({"status": ht.STATUS_READY, "items": [{"pin_id": PIN_ID_1, "status": "bogus"}]}, "bad item status"),
        ({"status": ht.STATUS_READY, "items": [{"pin_id": PIN_ID_1, "blocked_by": 1}]}, "bad blocked_by"),
        ("not-a-plan", "string plan"),
        (1, "int plan"),
    ):
        try:
            ht.run_teardown(bad_plan, _ports(EventLog(), ApplyFake(), DebtFake()))
        except ht.HarnessTeardownError as exc:
            check(exc.reason == ht.REASON_INVALID_PLAN, f"invalid plan raises: {label}")
        else:
            check(False, f"invalid plan did not raise: {label}")

    # Out-of-order items raise.
    plan = _multi_plan(2)
    reversed_items = list(reversed(plan.items))
    try:
        ht.run_teardown(reversed_items, _ports(EventLog(), ApplyFake(), DebtFake()))
    except ht.HarnessTeardownError as exc:
        check(exc.reason == ht.REASON_INVALID_PLAN, "out-of-order plan raises")
    else:
        check(False, "out-of-order plan did not raise")

    # no-seq item before seq item raises.
    bad_order = ht.TeardownPlan(
        episode_id=EPISODE_ID,
        status=ht.STATUS_READY,
        items=(_coerce_ready_item_without_seq(), plan.items[0]),
    )
    try:
        ht.run_teardown(bad_order, _ports(EventLog(), ApplyFake(), DebtFake()))
    except ht.HarnessTeardownError as exc:
        check(exc.reason == ht.REASON_INVALID_PLAN, "no-seq before seq raises")
    else:
        check(False, "no-seq before seq did not raise")

    # Missing event binding fails without apply.
    pin = _pin()
    plan = ht.plan_teardown(_episode(), [pin], [_contribution()])
    check(plan.status == ht.STATUS_READY, "missing binding plan ready")
    events = EventLog()
    apply = ApplyFake()
    result = ht.run_teardown(plan, _ports(events, apply, DebtFake()))
    check(result.status == ht.RUN_STATUS_FAILED, "missing binding failed")
    check(result.reason == ht.REASON_MISSING_EVENT_BINDING, "missing binding reason")
    check(apply.calls == [], "missing binding no apply")
    check(events.requests == [], "missing binding no events")

    # Invalid binding values.
    bad_bindings = (
        ("not-record", ht.REASON_INVALID_EVENT_BINDING),
        (_binding(harness_attempt_id=None), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(harness_attempt_id="bad"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(effect_id="bad"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(attempt=0), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(attempt="1"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(fence=-1), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(fence=2), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(binding_digest="bad"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(request_digest="bad"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(input_digest="bad"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(origin_effect_id=None), ht.REASON_MISSING_ORIGIN_EFFECT),
        (_binding(origin_effect_id="bad"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(profile="bad"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(profile=None), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(logical_artifact_id="bad"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(abi_version="bad"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(budget_digest="bad"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(state_revision=-1), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(state_revision="0"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(state_digest="bad"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(supersedes_attempt_id="bad"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(build_id=None), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(build_id="bad"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(external_execution_id="exec"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(external_obligation_id=EXTERNAL_OBLIGATION_ID), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(run_id=RUN_ID), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(driving_generation=1), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(run_id="bad", driving_generation=1), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(run_id=RUN_ID, driving_generation=-1), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(execution_lane="bad"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(boundary_digest=DIGEST_H), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(execution_lane="v25", boundary_digest="bad"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(pin_id=PIN_ID_2), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(contract_digest=DIGEST_G), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(descriptor_digest=DIGEST_H), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(prepared_expected_entity_seq=-1), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(dispatched_expected_entity_seq="1"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(torn_down_expected_entity_seq=-1), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(step_execution_id="bad"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(receipt_digest="bad"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(response_digest="bad"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(profile="s3_process"), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(profile="s3_process", build_id=None, external_execution_id="",
                  external_obligation_id=EXTERNAL_OBLIGATION_ID,
                  logical_artifact_id=DIGEST_G, abi_version=ht.S3_ABI_VERSION), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(profile="s3_process", build_id=None, external_execution_id="exec",
                  external_obligation_id="bad",
                  logical_artifact_id=DIGEST_G, abi_version=ht.S3_ABI_VERSION), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(profile="s3_process", build_id=None, external_execution_id="exec",
                  external_obligation_id=EXTERNAL_OBLIGATION_ID,
                  logical_artifact_id="bad", abi_version=ht.S3_ABI_VERSION), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(profile="s3_process", build_id=None, external_execution_id="exec",
                  external_obligation_id=EXTERNAL_OBLIGATION_ID,
                  logical_artifact_id=DIGEST_G, abi_version=ht.S1_ABI_VERSION), ht.REASON_INVALID_EVENT_BINDING),
        (_binding(profile="s3_process", external_execution_id="exec",
                  external_obligation_id=EXTERNAL_OBLIGATION_ID,
                  logical_artifact_id=DIGEST_G, abi_version=ht.S3_ABI_VERSION), ht.REASON_INVALID_EVENT_BINDING),
    )
    for binding, reason in bad_bindings:
        if isinstance(binding, dict):
            plan = _ready_plan(binding_overrides=binding)
        else:
            # Construct a plan item with a non-record binding to exercise run.
            base_plan = _ready_plan()
            plan = ht.TeardownPlan(
                episode_id=base_plan.episode_id,
                status=base_plan.status,
                items=(dataclasses.replace(base_plan.items[0], event_binding=binding),),
            )
        events = EventLog()
        apply = ApplyFake()
        result = ht.run_teardown(plan, _ports(events, apply, DebtFake()))
        check(result.status == ht.RUN_STATUS_FAILED, f"bad binding failed: {binding!r}")
        check(result.reason == reason, f"bad binding reason: {binding!r} got {result.reason}")
        check(apply.calls == [], f"bad binding no apply: {binding!r}")
        check(events.requests == [], f"bad binding no events: {binding!r}")

    # Ports validation.
    plan = _ready_plan()
    for bad_ports, label in (
        ({}, "empty mapping"),
        ({"event_append": EventLog()}, "missing apply"),
        ({"apply_teardown": ApplyFake()}, "missing append"),
        ({"event_append": EventLog(), "apply_teardown": ApplyFake()}, "missing debt"),
        ({"event_append": 1, "apply_teardown": ApplyFake(), "record_debt": DebtFake()}, "bad append"),
        ({"event_append": EventLog(), "apply_teardown": 1, "record_debt": DebtFake()}, "bad apply"),
        ({"event_append": EventLog(), "apply_teardown": ApplyFake(), "record_debt": 1}, "bad debt"),
        (object(), "empty object"),
    ):
        try:
            ht.run_teardown(plan, bad_ports)
        except ht.HarnessTeardownError as exc:
            check(exc.reason == ht.REASON_INVALID_PORT, f"invalid ports raise: {label}")
        else:
            check(False, f"invalid ports did not raise: {label}")

    # Ports object and combined object with record.
    class PortsObject:
        def __init__(self) -> None:
            self.events = EventLog()
            self.apply = ApplyFake()
            self.debt = DebtFake()

        def event_append(self, request: bytes) -> Any:
            return self.events(request)

        def apply_teardown(self, item: Any) -> Any:
            return self.apply(item)

        def record_debt(self, item: Any, reason: str) -> Any:
            return self.debt(item, reason)

    ports = PortsObject()
    result = ht.run_teardown(plan, ports)
    check(result.status == ht.RUN_STATUS_COMPLETE, "ports object run")
    check(len(ports.events.requests) == 3, "ports object events")

    class CombinedPorts:
        def __init__(self) -> None:
            self.events = EventLog()
            self.apply = ApplyFake()
            self.debt = DebtPortFake()

        def event_append(self, request: bytes) -> Any:
            return self.events(request)

        def apply_teardown(self, item: Any) -> Any:
            return self.apply(item)

        def record(self, item: Any, reason: str) -> Any:
            return self.debt.record(item, reason)

    combined = CombinedPorts()
    result = ht.run_teardown(plan, combined)
    check(result.status == ht.RUN_STATUS_COMPLETE, "combined ports object run")

    # Mapping with a plain "record" callable is also accepted.
    record_events = EventLog()
    result = ht.run_teardown(plan, {
        "event_append": record_events,
        "apply_teardown": ApplyFake(),
        "record": DebtFake(),
    })
    check(result.status == ht.RUN_STATUS_COMPLETE, "mapping record callable run")
    check(len(record_events.requests) == 3, "mapping record callable events")

    # record_debt can itself be a DebtPort object.
    debt_port = DebtPortFake()
    events = EventLog()
    result = ht.run_teardown(plan, {
        "event_append": events,
        "apply_teardown": ApplyFake(),
        "record_debt": debt_port,
    })
    check(result.status == ht.RUN_STATUS_COMPLETE, "record_debt DebtPort object run")
    check(debt_port.calls == [], "record_debt DebtPort not called on success")

    # Invalid item inside an otherwise valid plan fails without ports.
    bad_item_plan = {
        "status": ht.STATUS_READY,
        "items": [{
            "contribution_id": CONTRIBUTION_ID_1,
            "fiber_id": FIBER_ID,
            "episode_id": EPISODE_ID,
            "episode_epoch": EPOCH,
            "contract_digest": DIGEST_A,
            "descriptor_digest": DIGEST_B,
            "event_binding": _binding(),
        }],
    }
    events = EventLog()
    apply = ApplyFake()
    result = ht.run_teardown(bad_item_plan, _ports(events, apply, DebtFake()))
    check(result.status == ht.RUN_STATUS_FAILED, "item missing pin_id failed")
    check(result.reason == ht.REASON_INVALID_PLAN_ITEM, "item missing pin_id reason")
    check(apply.calls == [], "item missing pin_id no apply")

    # A blocked item inside a ready mapping becomes a blocked plan.
    blocked_item = plan.items[0]
    blocked_item = ht.TeardownItem(
        pin_id=blocked_item.pin_id,
        contribution_id=blocked_item.contribution_id,
        fiber_id=blocked_item.fiber_id,
        episode_id=blocked_item.episode_id,
        episode_epoch=blocked_item.episode_epoch,
        contract_digest=blocked_item.contract_digest,
        descriptor_digest=blocked_item.descriptor_digest,
        seq=blocked_item.seq,
        event_binding=blocked_item.event_binding,
        status=ht.STATUS_BLOCKED,
        blocked_reason="blocked_now",
    )
    mapping = {"status": ht.STATUS_READY, "items": [blocked_item]}
    events = EventLog()
    result = ht.run_teardown(mapping, _ports(events, ApplyFake(), DebtFake()))
    check(result.status == ht.RUN_STATUS_BLOCKED, "blocked item mapping blocked")
    check(result.reason == "blocked_now", "blocked item mapping reason")
    check(events.requests == [], "blocked item mapping no events")


def _coerce_ready_item_without_seq() -> ht.TeardownItem:
    return ht.TeardownItem(
        pin_id=PIN_ID_2,
        contribution_id=CONTRIBUTION_ID_2,
        fiber_id=FIBER_ID,
        episode_id=EPISODE_ID,
        episode_epoch=EPOCH,
        contract_digest=DIGEST_A,
        descriptor_digest=DIGEST_B,
        seq=None,
        event_binding=_binding(),
    )


# ---------------------------------------------------------------------------
# Readiness
# ---------------------------------------------------------------------------


def test_readiness_surface_and_ready() -> None:
    check(ht.STATUS_READY == "ready", "readiness ready status")
    check(ht.STATUS_BLOCKED == "blocked", "readiness blocked status")
    check(ht.STATUS_REFUSED == "refused", "readiness refused status")
    check(ht.REASON_DEBT_OPEN == "debt_open", "debt open reason")
    check(ht.REASON_CLEANUP_PENDING == "cleanup_pending", "cleanup pending reason")
    check(ht.REASON_EPISODE_NOT_CLOSED == "episode_not_closed", "episode not closed reason")
    check(ht.REASON_SUCCESSOR_NOT_READY == "successor_not_ready", "successor not ready reason")

    result = ht.evaluate_readiness(_episode(state="closed"), [], "clean")
    check(result.status == ht.STATUS_READY, "all clean ready")
    check(result.ready is True, "ready property")
    check(result.reason is None, "ready no reason")
    check(result.episode_id == EPISODE_ID, "ready episode id")
    check(result.episode_closed is True, "ready episode closed")
    check(result.dispose_ready is True, "ready dispose")
    check(result.successor_ready is True, "ready successor")
    check(result.dispose_allowed is True, "dispose allowed alias")
    check(result.successor_allowed is True, "successor allowed alias")
    check(result.successor_requested is False, "ready no successor request")
    check(result.blocking_debt_ids == (), "ready no blocking ids")
    check(result.accepted_unknown_debt_ids == (), "ready no accepted unknown")
    check(result.blocking_debt_count == 0, "ready zero blocking")
    check(result.cleanup_state == "clean", "ready cleanup state")
    check(result.debt_ids == (), "debt ids alias")

    # Closed detection variants.
    for episode in (
        _episode(state="closed"),
        {"episode_id": EPISODE_ID, "closed": True},
        {"episode_id": EPISODE_ID, "is_closed": True},
        {"episode_id": EPISODE_ID, "closed_at": "2026-12-27T00:00:00Z"},
    ):
        result = ht.evaluate_readiness(episode, [], "clean")
        check(result.status == ht.STATUS_READY, f"closed detection ready: {episode}")
        check(result.episode_closed is True, f"closed detection flag: {episode}")

    # Resolved debts do not block.
    result = ht.evaluate_readiness(
        _episode(state="closed"),
        [{"debt_id": DEBT_ID_1, "state": "resolved"}],
        "clean",
    )
    check(result.status == ht.STATUS_READY, "resolved debt ready")
    check(result.blocking_debt_ids == (), "resolved debt not blocking")

    # Debt kind is accepted (delivery does not get a special failure here).
    result = ht.evaluate_readiness(
        _episode(state="closed"),
        [{"debt_id": DEBT_ID_1, "state": "resolved", "kind": "delivery"}],
        "clean",
    )
    check(result.status == ht.STATUS_READY, "resolved delivery debt ready")

    # Missing debt list must be refused, not defaulted to empty.
    result = ht.evaluate_readiness(_episode(state="closed"), None, "clean")
    check(result.status == ht.STATUS_REFUSED, "missing debts refused")
    check(result.reason == ht.REASON_DEBTS_REQUIRED, "missing debts reason")
    check(result.ready is False, "missing debts not ready")
    check(result.dispose_ready is False, "missing debts dispose false")
    check(result.successor_ready is False, "missing debts successor false")

    # Explicit empty collections are valid.
    for debts in ([], (), {}, {}):
        result = ht.evaluate_readiness(_episode(state="closed"), debts, "clean")
        check(result.status == ht.STATUS_READY, f"explicit empty debts ready: {debts!r}")

    # Empty mapping and empty list are different from missing.
    result = ht.evaluate_readiness(_episode(state="closed"), {}, "clean")
    check(result.status == ht.STATUS_READY, "empty mapping debts ready")

    # Episode not closed.
    for state in ("closing", "active", "reloading", "open", "unknown"):
        result = ht.evaluate_readiness(_episode(state=state), [], "clean")
        check(result.status == ht.STATUS_BLOCKED, f"episode {state} blocked")
        check(result.reason == ht.REASON_EPISODE_NOT_CLOSED, f"episode {state} reason")
        check(result.dispose_ready is False, f"episode {state} dispose false")
        check(result.successor_ready is False, f"episode {state} successor false")
        check(result.episode_closed is False, f"episode {state} closed false")

    for episode in (None, "closed", 1, [], {"episode_id": EPISODE_ID}):
        result = ht.evaluate_readiness(episode, [], "clean")
        check(result.status == ht.STATUS_REFUSED, f"invalid episode refused: {episode!r}")
        check(result.reason == ht.REASON_INVALID_EPISODE, f"invalid episode reason: {episode!r}")
    for episode in (
        {"episode_id": "bad", "state": "closed"},
        {"episode_id": 1, "state": "closed"},
        {"episode_id": EPISODE_ID, "state": 1},
        {"episode_id": EPISODE_ID, "closed": "yes"},
    ):
        result = ht.evaluate_readiness(episode, [], "clean")
        check(result.status == ht.STATUS_REFUSED, f"invalid episode field refused: {episode!r}")
        check(result.reason == ht.REASON_INVALID_EPISODE, f"invalid episode field reason: {episode!r}")


def test_readiness_debts() -> None:
    # Blocking states.
    for state in ("open", "reconciling", "accepted_unknown"):
        result = ht.evaluate_readiness(
            _episode(state="closed"),
            [{"debt_id": DEBT_ID_1, "state": state}],
            "clean",
        )
        check(result.status == ht.STATUS_BLOCKED, f"debt {state} blocked")
        check(result.reason == ht.REASON_DEBT_OPEN, f"debt {state} reason")
        check(result.ready is False, f"debt {state} not ready")
        check(result.dispose_ready is False, f"debt {state} dispose false")
        check(result.successor_ready is False, f"debt {state} successor false")
        check(result.blocking_debt_ids == (DEBT_ID_1,), f"debt {state} blocking id")
        check(result.blocking_debt_count == 1, f"debt {state} count")
        if state == "accepted_unknown":
            check(result.accepted_unknown_debt_ids == (DEBT_ID_1,), "accepted_unknown id")
            check(result.accepted_unknown_debt_ids == result.blocking_debt_ids,
                  "accepted_unknown is blocking")
        else:
            check(result.accepted_unknown_debt_ids == (), f"debt {state} no accepted unknown")

    # accepted_unknown is explicitly not a success.
    result = ht.evaluate_readiness(
        _episode(state="closed"),
        [{"debt_id": DEBT_ID_1, "state": "accepted_unknown"}],
        "clean",
    )
    check(result.status != ht.STATUS_READY, "accepted_unknown not success")
    check(result.ready is False, "accepted_unknown ready false")
    check(result.dispose_allowed is False, "accepted_unknown dispose blocked")
    check(result.successor_allowed is False, "accepted_unknown successor blocked")

    # Mixed resolved + blocking; sorted blocking ids and count.
    result = ht.evaluate_readiness(
        _episode(state="closed"),
        [
            {"debt_id": DEBT_ID_2, "state": "resolved"},
            {"debt_id": DEBT_ID_1, "state": "open"},
            {"debt_id": DEBT_ID_2, "state": "reconciling"},
            {"debt_id": DEBT_ID_1, "state": "open"},
        ],
        "clean",
    )
    check(result.status == ht.STATUS_BLOCKED, "mixed debts blocked")
    check(result.blocking_debt_ids == (DEBT_ID_2, DEBT_ID_1), "blocking ids sorted")
    check(result.blocking_debt_count == 3, "blocking count includes duplicates")
    check(result.accepted_unknown_debt_ids == (), "mixed no accepted unknown")

    # Debt records may omit debt_id; they still block.
    result = ht.evaluate_readiness(
        _episode(state="closed"),
        [{"state": "open"}],
        "clean",
    )
    check(result.status == ht.STATUS_BLOCKED, "debt without id blocked")
    check(result.blocking_debt_ids == (), "debt without id no id")
    check(result.blocking_debt_count == 1, "debt without id count")

    # Single record and mapping keyed by debt id.
    result = ht.evaluate_readiness(
        _episode(state="closed"),
        {"debt_id": DEBT_ID_1, "state": "open"},
        "clean",
    )
    check(result.status == ht.STATUS_BLOCKED, "single debt record blocked")
    result = ht.evaluate_readiness(
        _episode(state="closed"),
        {DEBT_ID_1: {"state": "open"}},
        "clean",
    )
    check(result.status == ht.STATUS_BLOCKED, "mapping keyed debt blocked")
    check(result.blocking_debt_ids == (DEBT_ID_1,), "mapping key injected")
    result = ht.evaluate_readiness(
        _episode(state="closed"),
        {DEBT_ID_1: "open"},
        "clean",
    )
    check(result.status == ht.STATUS_BLOCKED, "mapping state string blocked")
    check(result.blocking_debt_ids == (DEBT_ID_1,), "mapping state string id")

    # Invalid debt inputs.
    for debts in (
        "open", 1, True, [1], ["open"],
        [{"state": "bogus"}],
        [{"state": "OPEN"}],
        [{"state": 1}],
        [{"state": None}],
        [{}],
        [{"debt_id": "bad", "state": "open"}],
        [{"debt_id": DEBT_ID_1.upper(), "state": "open"}],
        [{"debt_id": DEBT_ID_1, "state": "open", "kind": 1}],
        {DEBT_ID_1: {"state": "bogus"}},
    ):
        result = ht.evaluate_readiness(_episode(state="closed"), debts, "clean")
        check(result.status == ht.STATUS_REFUSED, f"invalid debts refused: {debts!r}")
        check(result.reason in (ht.REASON_INVALID_DEBTS, ht.REASON_INVALID_DEBT),
              f"invalid debts reason: {debts!r}")

    # Generator input is accepted.
    result = ht.evaluate_readiness(
        _episode(state="closed"),
        (debt for debt in [{"debt_id": DEBT_ID_1, "state": "resolved"}]),
        "clean",
    )
    check(result.status == ht.STATUS_READY, "generator debts accepted")


def test_readiness_cleanup() -> None:
    clean_values = (
        "clean", "complete", "completed", "done", "ok", "none", "resolved",
        "success", "succeeded", "CLEAN", " complete ", "ready", "idle",
        {"state": "clean"},
        {"ready": True},
        {"idle": True},
        {"status": "complete"},
        {"cleanup_state": "done"},
        {"pending": False},
        {"pending": 0},
        {"unknown": False},
        {"complete": True},
        {"clean": True},
        {"remaining": 0},
        {"items": []},
        {"items": [{"state": "complete"}]},
        {"items": ["clean", {"state": "done"}]},
        [],
        ["clean"],
        ["complete", {"state": "done"}],
    )
    for cleanup in clean_values:
        result = ht.evaluate_readiness(_episode(state="closed"), [], cleanup)
        check(result.status == ht.STATUS_READY, f"clean cleanup ready: {cleanup!r}")
        check(result.cleanup_state == "clean", f"clean cleanup state: {cleanup!r}")
        check(result.dispose_ready is True, f"clean cleanup dispose: {cleanup!r}")
        check(result.successor_ready is True, f"clean cleanup successor: {cleanup!r}")

    pending_values = (
        "pending", "in_progress", "inprogress", "running", "open", "active",
        "queued", "waiting", "incomplete", "deferred",
        "unknown", "uncertain", "ambiguous", "reconciling", "blocked",
        {"state": "pending"},
        {"status": "unknown"},
        {"cleanup_state": "in_progress"},
        {"pending": True},
        {"pending": 2},
        {"unknown": True},
        {"in_progress": True},
        {"complete": False},
        {"remaining": 2},
        {"items": [{"state": "pending"}]},
        {"items": ["unknown"]},
        {"state": "clean", "unknown": True},
        {"state": "clean", "pending": 1},
        ["pending"],
        ["clean", {"state": "unknown"}],
    )
    for cleanup in pending_values:
        result = ht.evaluate_readiness(_episode(state="closed"), [], cleanup)
        check(result.status == ht.STATUS_BLOCKED, f"pending cleanup blocked: {cleanup!r}")
        check(result.reason == ht.REASON_CLEANUP_PENDING, f"pending cleanup reason: {cleanup!r}")
        check(result.cleanup_state in ("pending", "unknown"), f"pending cleanup state: {cleanup!r}")
        check(result.successor_ready is False, f"pending cleanup successor false: {cleanup!r}")
        check(result.dispose_ready is True, f"pending cleanup does not block dispose: {cleanup!r}")

    invalid_values = (
        None, True, False, 1, "", "bogus", "pending-ish", "unknown-ish",
        {}, {"state": "bogus"}, {"state": 1}, {"status": None},
        {"pending": "yes"}, {"pending": -1}, {"unknown": "yes"},
        {"complete": 1}, {"remaining": -1}, {"remaining": "2"},
        {"items": "not-list"}, {"items": 1}, {"items": [1]},
        {"items": [{"state": "bogus"}]}, ["bogus"], [1], [None],
    )
    for cleanup in invalid_values:
        result = ht.evaluate_readiness(_episode(state="closed"), [], cleanup)
        check(result.status == ht.STATUS_REFUSED, f"invalid cleanup refused: {cleanup!r}")
        check(result.reason in (ht.REASON_CLEANUP_REQUIRED, ht.REASON_INVALID_CLEANUP),
              f"invalid cleanup reason: {cleanup!r}")

    result = ht.evaluate_readiness(_episode(state="closed"), [], None)
    check(result.reason == ht.REASON_CLEANUP_REQUIRED, "missing cleanup reason")

    # Precedence: debt before cleanup, cleanup before episode.
    result = ht.evaluate_readiness(
        _episode(state="closed"),
        [{"debt_id": DEBT_ID_1, "state": "open"}],
        "pending",
    )
    check(result.status == ht.STATUS_BLOCKED, "debt+cleanup blocked")
    check(result.reason == ht.REASON_DEBT_OPEN, "debt before cleanup")
    check(result.cleanup_state == "pending", "cleanup state still reported")

    result = ht.evaluate_readiness(_episode(state="closing"), [], "pending")
    check(result.status == ht.STATUS_BLOCKED, "cleanup+closing blocked")
    check(result.reason == ht.REASON_CLEANUP_PENDING, "cleanup before episode")
    check(result.dispose_ready is False, "closing cleanup dispose false")

    result = ht.evaluate_readiness(_episode(state="closed"), [], "unknown")
    check(result.cleanup_state == "unknown", "unknown cleanup reported")


def test_readiness_successor() -> None:
    # No request or falsy request.
    for successor in (None, False):
        result = ht.evaluate_readiness(_episode(state="closed"), [], "clean", successor)
        check(result.status == ht.STATUS_READY, f"successor {successor!r} ready")
        check(result.successor_requested is False, f"successor {successor!r} not requested")
        check(result.successor_ready is True, f"successor {successor!r} allowed")

    # True and proven records.
    for successor in (
        True,
        {"ready": True},
        {"requested": True, "ready": True},
        {"state": "ready"},
        {"stage": "ready_for_successor"},
        {"stage": "ready_for_successor", "ready": True},
        {"requested": False, "ready": False},
        "ready",
        "ready_for_successor",
    ):
        result = ht.evaluate_readiness(_episode(state="closed"), [], "clean", successor)
        check(result.status == ht.STATUS_READY, f"successor proven ready: {successor!r}")
        check(result.successor_ready is True, f"successor proven flag: {successor!r}")

    # Requested but not ready.
    for successor in (
        {"ready": False},
        {"requested": True, "ready": False},
        {"requested": True},
        {"stage": "drain"},
        {"stage": "teardown"},
        {"state": "pending"},
        {"requested": True, "state": "pending"},
        "pending",
        "not-ready",
        "",
        {},
    ):
        result = ht.evaluate_readiness(_episode(state="closed"), [], "clean", successor)
        check(result.status == ht.STATUS_BLOCKED, f"successor not ready blocked: {successor!r}")
        check(result.reason == ht.REASON_SUCCESSOR_NOT_READY,
              f"successor not ready reason: {successor!r}")
        check(result.successor_requested is True, f"successor requested: {successor!r}")
        check(result.successor_ready is False, f"successor not ready flag: {successor!r}")
        check(result.dispose_ready is True, f"successor not ready dispose stays: {successor!r}")
        check(result.successor_allowed is False, f"successor not ready allowed false: {successor!r}")

    # Invalid successor records.
    for successor in (
        1, 0, [], ["ready"], {"ready": 1}, {"requested": "yes"},
        {"state": 1}, {"stage": 1},
    ):
        result = ht.evaluate_readiness(_episode(state="closed"), [], "clean", successor)
        check(result.status == ht.STATUS_REFUSED, f"invalid successor refused: {successor!r}")
        check(result.reason == ht.REASON_INVALID_SUCCESSOR,
              f"invalid successor reason: {successor!r}")

    # Base readiness failures win over successor-specific readiness.
    result = ht.evaluate_readiness(
        _episode(state="closed"),
        [{"debt_id": DEBT_ID_1, "state": "open"}],
        "clean",
        {"requested": True, "ready": False},
    )
    check(result.status == ht.STATUS_BLOCKED, "successor+debt blocked")
    check(result.reason == ht.REASON_DEBT_OPEN, "successor+debt reason")
    check(result.successor_requested is True, "successor+debt requested")
    check(result.successor_ready is False, "successor+debt successor false")

    result = ht.evaluate_readiness(
        _episode(state="closed"), [], "pending", {"requested": True, "ready": False},
    )
    check(result.reason == ht.REASON_CLEANUP_PENDING, "successor+cleanup reason")

    result = ht.evaluate_readiness(
        _episode(state="closing"), [], "clean", {"requested": True, "ready": False},
    )
    check(result.reason == ht.REASON_EPISODE_NOT_CLOSED, "successor+episode reason")

    result = ht.evaluate_readiness(
        _episode(state="closed"), None, "clean", {"requested": True, "ready": True},
    )
    check(result.status == ht.STATUS_REFUSED, "successor+missing debts refused")
    check(result.reason == ht.REASON_DEBTS_REQUIRED, "successor+missing debts reason")

    # Accepted unknown blocks successor too.
    result = ht.evaluate_readiness(
        _episode(state="closed"),
        [{"debt_id": DEBT_ID_1, "state": "accepted_unknown"}],
        "clean",
        {"requested": True, "ready": True},
    )
    check(result.status == ht.STATUS_BLOCKED, "accepted_unknown+successor blocked")
    check(result.reason == ht.REASON_DEBT_OPEN, "accepted_unknown+successor reason")
    check(result.successor_ready is False, "accepted_unknown+successor false")

    # Purity: repeated calls and unchanged inputs.
    episode = _episode(state="closed")
    debts = [{"debt_id": DEBT_ID_1, "state": "open"}]
    cleanup = {"state": "pending"}
    snapshot = (dict(episode), [dict(item) for item in debts], dict(cleanup))
    first = ht.evaluate_readiness(episode, debts, cleanup, {"ready": False})
    second = ht.evaluate_readiness(episode, debts, cleanup, {"ready": False})
    check(first == second, "readiness deterministic")
    check(episode == snapshot[0], "readiness episode unchanged")
    check(debts == snapshot[1], "readiness debts unchanged")
    check(cleanup == snapshot[2], "readiness cleanup unchanged")


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------


def main() -> int:
    test_surface()
    test_episode_validation()
    test_pin_required_and_empty()
    test_pin_validation()
    test_ordering_and_blocked()
    test_run_success()
    test_run_replay()
    test_run_apply_failures()
    test_run_event_errors()
    test_run_plan_and_ports()
    test_readiness_surface_and_ready()
    test_readiness_debts()
    test_readiness_cleanup()
    test_readiness_successor()
    if CASES < 200:
        raise AssertionError(f"expected at least 200 cases, got {CASES}")
    print(f"PASS: {CASES} cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
