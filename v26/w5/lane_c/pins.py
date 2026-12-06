"""Shared frozen provenance pins for v26 W5 Lane C infrastructure."""
from __future__ import annotations

import sys as _identity_sys
_identity_module = _identity_sys.modules[__name__]
if __name__.startswith("v26.w5.lane_c."):
    _identity_sys.modules.setdefault("lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)
elif __name__.startswith("lane_c."):
    _identity_sys.modules.setdefault("v26.w5.lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)

PINNED_W4_RUN_ID = "w4-20261205T203321Z-59514x324000"
PINNED_W4_SUMMARY_SHA256 = "db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f"
PINNED_W4_HANDOFF_SHA256 = "f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9"
PINNED_INPUT_MANIFEST_SHA256 = "16f47bef5ac614b9155d60ed725f769c7a6235774759d022f7d97e9a3bfea2f7"
PINNED_DEEP_PLAN_INPUT_SHA256 = "f3514c40789b05464b9d4e79cf72f301977938b11e572e6a39ce1108e5075af3"
PINNED_DEEP_PLAN_SHA256 = "46705942b1453c101bfde791df098a1283e4c81c5c9aadec10f10d8ca107ecfe"
PINNED_IMPLEMENTATION_AUTHORIZATION_SHA256 = "bf235330811cf6ece77717f5f46a3d1ba1bbc88733af7bc804450b3bec20bbd8"
IMPLEMENTATION_AUTHORIZATION_EXACT_TEXT = "开始 W5 orchestrate 实施"
EXPECTED_FORBIDDEN_DEPENDENCIES = [
    "production_schema",
    "external_compensation_settlement",
    "compensation_retry_reconcile",
    "owner_repair",
    "retention_gc",
    "complete_observation_isolation",
    "pinc_relied_guard",
]
