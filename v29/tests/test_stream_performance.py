#!/usr/bin/env python3
"""V29 G8-S S7c performance gate (real scratch PG, one process/thread).

Budgets (Deep Plan §10, only tightened):
* control append p95 < 20 ms;
* read page of 64 entries p95 < 30 ms;
* wake -> delivery p95 < 100 ms;
* fallback detection < 1 s.

The gate reports p50/p95/p99, sample count, bytes/page, listener count, PG
version and a three-round noise estimate.  If the p95 noise exceeds 20%, the
run is reported as ``not_run: perf_environment_unstable`` with the raw values
instead of claiming a pass.  No network, no real provider.
"""
from __future__ import annotations

import math
import os
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import v29.migrations as migrations  # noqa: E402
import test_stream_model_append as mt  # noqa: E402
import test_stream_backpressure as bp  # noqa: E402
from v29.cordis.stream_reader import ReadPrincipal, SqlStreamPageSource, StreamReader  # noqa: E402
from v29.cordis.stream_writer import ModelTextWriter  # noqa: E402
from v29.streams import contracts as wire  # noqa: E402
from v29.streams import producer as producer_mod  # noqa: E402
from v29.streams.subscriptions import (  # noqa: E402
    BoundedLongPoll, NullWakeSource, PollLimits,
)

CASES = 0
CONTROL_SAMPLES = 600
READ_SAMPLES = 20
WAKE_SAMPLES = 20
PAYLOAD = b"12345678"


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def percentile(values: Iterable[float], p: float) -> float:
    """Nearest-rank percentile; deterministic and dependency-free."""

    if not 0 < p <= 1:
        raise ValueError("p must be in (0, 1]")
    ordered = sorted(float(value) for value in values)
    if not ordered:
        raise ValueError("values must be non-empty")
    rank = max(1, math.ceil(p * len(ordered)))
    return ordered[rank - 1]


class BytesPayloads:
    """Exact 8-byte payload source for the read-page benchmark."""

    def read(self, payload_ref: str, cas_offset: int = 0, byte_length: int | None = None) -> bytes:
        if byte_length is not None and byte_length != len(PAYLOAD):
            raise RuntimeError("benchmark payload length")
        return PAYLOAD


def _ms(started: float) -> float:
    return (time.perf_counter() - started) * 1000.0


def _noise_pct(rounds: list[float]) -> float:
    low, high = min(rounds), max(rounds)
    median = sorted(rounds)[len(rounds) // 2]
    if median <= 0:
        return 0.0
    return (high - low) / median * 100.0


def main() -> int:
    check(percentile([1, 2, 3, 4], 0.5) == 2, "percentile p50 self-test")
    check(percentile([1, 2, 3, 4], 0.95) == 4, "percentile p95 self-test")
    check(percentile([5], 1.0) == 5, "percentile single-value self-test")

    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g8s-perf") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        registry = migrations._load_step_registry(profile="g8s-next")
        boot = cluster.connect()
        try:
            applied = migrations._apply_registered_steps(boot, registry)
            check(applied[-1] == 33, "g8s-next applies through step 33")
            with boot.cursor() as cursor:
                cursor.execute("SELECT current_setting('server_version')")
                pg_version = cursor.fetchone()[0]
        finally:
            boot.close()

        world = mt._open_world(cluster)
        try:
            started = mt._start_run(world)
            run_id = started["run_id"]
            mt._ensure_stream(world.runtime, run_id)
            effect_id = mt._ready_model_effect(world.bootstrap, run_id)
            claim = mt._claim_effect(world.runtime, effect_id)
            producer = producer_mod.ModelTextProducer(
                run_id=run_id, effect_id=effect_id, claim=wire.ClaimToken.from_mapping(claim)
            )
            ref = wire.payload_ref_for_bytes(PAYLOAD)
            writer = ModelTextWriter(world.runtime)
            control: list[float] = []
            round_p95: list[float] = []
            sample_index = 0
            for _round_index in range(3):
                round_values: list[float] = []
                for _ in range(CONTROL_SAMPLES // 3):
                    sample_index += 1
                    index = sample_index
                    request = producer.request(delta_index=index, payload_ref={
                        "sha256": ref.sha256, "byte_length": ref.byte_length,
                    })
                    begin = time.perf_counter()
                    result = writer.append(request)
                    elapsed = _ms(begin)
                    check(result.committed, f"control append {index} committed")
                    control.append(elapsed)
                    round_values.append(elapsed)
                round_p95.append(percentile(round_values, 0.95))
            check(len(control) == CONTROL_SAMPLES, "control append sample count")

            # Read a 64-entry page; the fake payload source returns exact bytes.
            page_source = SqlStreamPageSource(
                lambda: cluster.connect(login=world.runtime_login)
            )
            reader = StreamReader(page_source, BytesPayloads())
            with world.bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT binding_generation FROM v29_cordis.run_stream_state WHERE run_id=%s::uuid",
                    (run_id,),
                )
                binding_generation = cursor.fetchone()[0]
            world.bootstrap.rollback()
            principal = ReadPrincipal(
                principal_id=world.runtime_login,
                session_id=started["session_id"],
                run_id=run_id,
                binding_generation=binding_generation,
            )
            read_samples: list[float] = []
            for _ in range(READ_SAMPLES):
                begin = time.perf_counter()
                page = reader.read(principal, limit=64)
                read_samples.append(_ms(begin))
                check(len(page.chunks) == 64, "read page returns 64 entries")
            bytes_per_page = sum(chunk.byte_length for chunk in page.chunks)

            # Wake -> delivery: append one chunk and wait for the SQL trigger hint.
            listener = cluster.connect()
            wake = None
            wake_samples: list[float] = []
            try:
                from v29.streams.subscriptions import PostgresWakeSource
                wake = PostgresWakeSource(listener)
                # Drain any hints from the control appends before measuring.
                wake.wait_run(run_id, 0.05)
                for sample in range(WAKE_SAMPLES):
                    index = CONTROL_SAMPLES + sample + 1
                    request = producer.request(delta_index=index, payload_ref={
                        "sha256": ref.sha256, "byte_length": ref.byte_length,
                    })
                    begin = time.perf_counter()
                    result = writer.append(request)
                    delivered = wake.wait_run(run_id, 1.0)
                    elapsed = _ms(begin)
                    check(result.committed, f"wake sample {index} committed")
                    check(delivered, "wake hint delivered after commit")
                    wake_samples.append(elapsed)
            finally:
                if wake is not None:
                    wake.close()
                listener.close()

            fallback_reader = bp.ScriptedReader([
                bp.page(bp.principal(), after=0),
                bp.page(bp.principal(), after=0),
                bp.page(bp.principal(), chunks=(bp.chunk(1),), after=0),
            ])
            fallback_poll = BoundedLongPoll(
                bp.StreamSubscriptions(),
                fallback_reader,
                wake_source=NullWakeSource(sleep=lambda _s: time.sleep(0.01)),
            )
            begin = time.perf_counter()
            fallback = fallback_poll.run(
                bp.principal(),
                limits=PollLimits(poll_interval_s=0.01, max_wait_s=1.0, max_pages=8),
            )
            fallback_ms = _ms(begin)
            check(fallback.status == "ready" and fallback_ms < 1000.0,
                  f"fallback recovered in {fallback_ms:.1f}ms")

            control_p50 = percentile(control, 0.50)
            control_p95 = percentile(control, 0.95)
            control_p99 = percentile(control, 0.99)
            read_p50 = percentile(read_samples, 0.50)
            read_p95 = percentile(read_samples, 0.95)
            read_p99 = percentile(read_samples, 0.99)
            wake_p50 = percentile(wake_samples, 0.50)
            wake_p95 = percentile(wake_samples, 0.95)
            wake_p99 = percentile(wake_samples, 0.99)
            noise = _noise_pct(round_p95)
            evidence = (
                f"control_p50_ms={control_p50:.3f} control_p95_ms={control_p95:.3f} "
                f"control_p99_ms={control_p99:.3f} samples={len(control)} "
                f"read_p50_ms={read_p50:.3f} read_p95_ms={read_p95:.3f} "
                f"read_p99_ms={read_p99:.3f} read_samples={len(read_samples)} "
                f"bytes_per_page={bytes_per_page} "
                f"wake_p50_ms={wake_p50:.3f} wake_p95_ms={wake_p95:.3f} "
                f"wake_p99_ms={wake_p99:.3f} wake_samples={len(wake_samples)} "
                f"fallback_ms={fallback_ms:.3f} listeners=1 "
                f"pg_version={pg_version} env_noise_pct={noise:.2f}"
            )
            print(evidence)
            check(noise <= 20.0, f"p95 noise {noise:.2f}% exceeds 20%")
            check(control_p95 < 20.0, f"control append p95 {control_p95:.3f}ms exceeds 20ms")
            check(read_p95 < 30.0, f"read page p95 {read_p95:.3f}ms exceeds 30ms")
            check(wake_p95 < 100.0, f"wake delivery p95 {wake_p95:.3f}ms exceeds 100ms")
        finally:
            world.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "perf scratch cleanup proof")
    print(f"[passed] v29 g8s stream performance; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
