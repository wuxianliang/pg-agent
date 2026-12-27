#!/usr/bin/env python3
"""WP1a live gate: real listener child claim/settle through advance_v2."""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "v29" / "tests"))

import v29.tests.cordis_b5_fixture as fx  # noqa: E402
import v29.tests.test_g2_lifecycle_recovery as g2  # noqa: E402
from v29.runtime.harness_listener import HarnessListenerDriver, ListenerClaim  # noqa: E402

CASES = 0


def check(value: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(label)


def _advance(writer, effect_id, envelope):
    return fx.advance(writer, effect_id, envelope)


def _status(connection, effect_id):
    return fx._read_dicts(connection, "SELECT status, outcome FROM v29_cordis.effects WHERE effect_id=%s::uuid", (effect_id,))


def check_live() -> None:
    with fx.scratch_chain("wp1-listener") as chain:
        writer = chain.login_connection
        owner = g2.install_root_world(chain, writer, "wp1 root")
        fixture = g2.host_fixture(chain, writer, owner, "serial", "wp1", listeners=2)
        runtime = fx.open_login(chain.cluster, "v29_runtime").connection
        driver = HarnessListenerDriver(lambda effect_id, envelope: _advance(runtime, effect_id, envelope), lease_ms=30_000)

        def settle_first(mode: str, disposition: str, value=None):
            fx_ = g2.host_fixture(chain, writer, owner, mode, f"wp1-{mode}", listeners=1)
            children = fx_["children"]
            check(len(children) >= 1, f"{mode}: listener child materialized")
            effect_id = children[0]["effect_id"]
            claimed = driver.claim(effect_id)
            check(isinstance(claimed.token, dict), f"{mode}: claim token")
            driver.settle(claimed, disposition=disposition, value=value,
                          code="wp1_error" if disposition == "error" else None)
            rows = _status(chain.bootstrap, effect_id)
            check(len(rows) == 1, f"{mode}: row exists")
            check(rows[0]["status"] in ("succeeded", "failed", "unknown"), f"{mode}: settled {rows[0]}")

        for mode in ("emit", "parallel", "serial", "bail", "waterfall"):
            settle_first(mode, "ok", {"mode": mode})
        settle_first("serial", "error")
        settle_first("serial", "unknown")


def main() -> int:
    check_live()
    print(f"[passed] v29 g5h listener live; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        print(f"[failed] v29 g5h listener live; cases={CASES}", file=sys.stderr)
        raise
