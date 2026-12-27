#!/usr/bin/env python3
"""R2-05c live: bind the root install's G5 artifact and read it through a real pin."""
from __future__ import annotations
import json, sys, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "v29" / "tests"))
CASES = 0

def check(v, label):
    global CASES
    CASES += 1
    if not v: raise AssertionError(label)

def call(conn, sql, payload):
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    with conn.cursor() as c:
        c.execute(sql, (raw,)); row = c.fetchone()
    val = row[0]
    if isinstance(val, memoryview): val = val.tobytes()
    return json.loads(bytes(val).decode())

def main():
    import test_harness_dispatch_live as r1
    world = r1.build_world()
    try:
        art = world.artifacts["ok"]
        b = world.bootstrap
        with b.cursor() as c:
            c.execute("SELECT fiber_id FROM v29_cordis.fibers WHERE owner_fiber_id IS NULL")
            root_fiber = str(c.fetchone()[0])
            c.execute("SELECT episode_id FROM v29_cordis.episodes WHERE fiber_id=%s::uuid AND closed_at IS NULL", (root_fiber,))
            root_episode = str(c.fetchone()[0])
            c.execute("SELECT i.install_id FROM v29_cordis.fibers f JOIN v29_cordis.installs i ON i.install_id=f.install_id WHERE f.fiber_id=%s::uuid", (root_fiber,))
            root_install = str(c.fetchone()[0])
            c.execute("SELECT attestation_id FROM pgagent_wasm.artifact_build_attestation WHERE build_id=%s", (art["build_id"],))
            attestation = str(c.fetchone()[0])
            c.execute("SELECT epoch FROM v29_cordis.episodes WHERE episode_id=%s::uuid", (root_episode,))
            root_epoch = int(c.fetchone()[0])
        rt = world.connect_runtime()
        bound = call(rt, "SELECT v29_cordis.harness_bind_install_artifact(%s::bytea)", {
            "v": 1, "install_id": root_install, "build_id": art["build_id"], "approval_id": art["approval_id"],
            "attestation_id": attestation, "admission_id": art["admission_id"], "artifact_digest": art["artifact_digest"]})
        check(bound["disposition"] == "committed", f"bind committed {bound}")
        again = call(rt, "SELECT v29_cordis.harness_bind_install_artifact(%s::bytea)", {
            "v": 1, "install_id": root_install, "build_id": art["build_id"], "approval_id": art["approval_id"],
            "attestation_id": attestation, "admission_id": art["admission_id"], "artifact_digest": art["artifact_digest"]})
        check(again["disposition"] == "refused" and again["reason"] == "already_bound", "bind is immutable")
        digest = "a" * 64
        contribution = uuid.uuid4(); pin = uuid.uuid4()
        with b.cursor() as c:
            c.execute("SELECT coalesce(max(seq),0)+1 FROM v29_cordis.contributions WHERE fiber_id=%s::uuid AND episode_id=%s::uuid", (root_fiber, root_epoch and root_episode))
            seq = int(c.fetchone()[0])
            descriptor = {"listener_id": "r2", "event": "fiber.activated", "mode": "serial", "priority": 0,
                          "filter": None, "exec": {"type": "host"}, "sync_reads": False}
            c.execute("INSERT INTO v29_cordis.contributions (contribution_id, fiber_id, episode_id, seq, kind, key, descriptor, descriptor_digest, inverse, inverse_digest, contract_version, contract_digest, state) "
                      "VALUES (%s,%s,%s,%s,'service','k',%s::jsonb,%s,'{}'::jsonb,%s,'v1',%s,'active')",
                      (str(contribution), root_fiber, root_episode, seq, json.dumps(descriptor, sort_keys=True), digest, digest, digest))
            c.execute("INSERT INTO v29_cordis.pins (pin_id, consumer_run_id, key, contribution_id, provider_fiber_id, provider_episode_id, provider_epoch, contract_digest, frozen_descriptor) "
                      "VALUES (%s,%s,'k',%s,%s,%s,%s,%s,%s::jsonb)",
                      (str(pin), world.fixture_run_id, str(contribution), root_fiber, root_episode, root_epoch, digest, json.dumps(descriptor, sort_keys=True)))
        b.commit()
        identity = call(rt, "SELECT v29_cordis.harness_identity_get_v2(%s::bytea)", {"v": 1, "pin_id": str(pin)})
        check(identity["found"] is True, f"identity found {identity}")
        check(identity["build_id"] == art["build_id"], "build id")
        check(identity["admission_id"] == art["admission_id"], "admission id")
        check(identity["artifact_digest"] == art["artifact_digest"], "artifact digest")
        check(identity["contract_digest"] == digest, "contract digest")
        print(f"[passed] v29 g5h install binding; cases={CASES}; live=true")
        rt.close()
        return 0
    finally:
        world.close()

if __name__ == "__main__":
    try: raise SystemExit(main())
    except Exception:
        print(f"[failed] v29 g5h install binding; cases={CASES}", file=sys.stderr); raise
