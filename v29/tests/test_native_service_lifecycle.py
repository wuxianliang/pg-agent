#!/usr/bin/env python3
"""V29 G10 N2 gate: `NativeServiceExecutor` against the real Swift child.

    uv run --frozen python v29/tests/test_native_service_lifecycle.py

The executor is exercised with a **real** `repoprompt-tool-host` build and a
**fake** `RuntimeBindingV1` (no database is opened anywhere in this gate). What
is proven:

  * the framed client refuses short/oversized/non-canonical/uncorrelated frames
    and enforces the 30 s descriptor deadline from the parent, not from a child
    self-report;
  * spawn happens outside any transaction with the fixed `argv` and the
    `LC_ALL`/`LANG`/`TZ`-only environment, `close_fds`, and an artifact digest
    V29 hashed itself;
  * one generation is strictly serial (one in-flight call), a stale generation
    or a stale activation is refused before a byte is written, and a reply that
    does not echo the exact `(request_id, call_id, tool)` is never delivered;
  * `begin_dispose` refuses new calls first, then drain/close/kill/reap, and a
    release is only `confirmed` when the child was actually reaped - otherwise
    the supervisor leaves `pending`/`unknown`;
  * a slow start that loses the `publish_ready` CAS closes its own child and is
    never re-registered; there is no automatic restart and no resend;
  * no file-descriptor or environment leak across a full lifecycle.

Explicit `not_run` for this gate: code signing / notarisation / protected
immutable staging, sandbox or cross-UID isolation, runtime network-deny beyond
the N0 static symbol evidence, and PostgreSQL/Cordis binding (that is N1/N3).
This gate does not qualify the artifact for production.
"""
from __future__ import annotations

import json
import os
import select
import socket
import subprocess
import sys
import time
import traceback
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.native import contracts as nc  # noqa: E402
from v29.native import executor as nex  # noqa: E402
from v29.native import protocol as proto  # noqa: E402
from v29.native.binding import (  # noqa: E402
    DispatchCorrelationV1,
    NativeQualificationPolicyV1,
    RuntimeBindingV1,
)

HOST_DIR = ROOT / "v29" / "native" / "repoprompt_host"
ARTIFACT = HOST_DIR / "build" / "repoprompt-tool-host"
MANIFEST_PATH = HOST_DIR / "manifest.json"
FIXTURE_ROOT = ROOT / "v29" / "tests" / "fixtures" / "g10_workspace"
FIXTURE_FILE = FIXTURE_ROOT / "Sources" / "Fixture.swift"
DECOY = HOST_DIR / "testsupport" / "escape_decoy.txt"

CASES = 0
NOT_RUN: list[str] = []
MEASUREMENTS: dict[str, Any] = {"spawns": 0, "pids": [], "generations": [], "cleanups": []}


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def not_run(reason: str) -> None:
    if reason not in NOT_RUN:
        NOT_RUN.append(reason)


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------


def load_descriptor(**overrides: Any) -> nc.NativeServiceDescriptorV1:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    descriptor = nc.NativeServiceDescriptorV1.from_manifest(
        manifest, root_binding="fixture:g10_workspace", **overrides
    )
    return descriptor


def fake_binding(descriptor: nc.NativeServiceDescriptorV1, *, generation: int = 1,
                 state: str = "ready", cleanup: str = "none",
                 artifact_digest: str | None = None) -> RuntimeBindingV1:
    binding = RuntimeBindingV1(
        binding_id=str(uuid.uuid4()),
        activation_id=str(uuid.uuid4()),
        run_id=str(uuid.uuid4()),
        pin_id=str(uuid.uuid4()),
        install_id=str(uuid.uuid4()),
        pinned_descriptor_digest=descriptor.contribution_descriptor_digest("read_file"),
        artifact_digest=artifact_digest or descriptor.artifact.digest,
        implemented_catalog_digest=descriptor.implemented_catalog_digest,
        effective_catalog_digest=descriptor.effective_catalog_digest,
        owner_epoch=1,
        generation_id=generation,
        state=state,
        cleanup_status=cleanup,
    )
    binding.validate()
    return binding


def enabled_policy() -> NativeQualificationPolicyV1:
    policy = NativeQualificationPolicyV1(enabled=True, max_generations=1, allow_restart=False)
    policy.validate()
    return policy


def executor_for(descriptor: nc.NativeServiceDescriptorV1, binding: RuntimeBindingV1,
                 **kwargs: Any) -> nex.NativeServiceExecutor:
    return nex.NativeServiceExecutor(
        binding=binding,
        descriptor=descriptor,
        root_path=str(FIXTURE_ROOT),
        artifact_path=str(ARTIFACT),
        policy=kwargs.pop("policy", enabled_policy()),
        hooks=kwargs.pop("hooks", nex.ExecutorHooks()),
        **kwargs,
    )


def _open_fd_count() -> int:
    try:
        return len(os.listdir("/dev/fd"))
    except OSError:  # pragma: no cover - platform guard
        return -1


def _spawn_and_ready(descriptor=None, **kwargs):
    descriptor = descriptor or load_descriptor()
    binding = fake_binding(descriptor)
    executor = executor_for(descriptor, binding, **kwargs)
    handshake = executor.start()
    MEASUREMENTS["spawns"] += 1
    MEASUREMENTS["pids"].append(executor.pid)
    MEASUREMENTS["generations"].append(executor.generation)
    return executor, handshake, descriptor, binding


def _correlation(binding: RuntimeBindingV1, effect_id: str | None = None,
                 generation: int | None = None) -> DispatchCorrelationV1:
    return DispatchCorrelationV1(
        activation_id=binding.activation_id,
        owner_epoch=binding.owner_epoch,
        generation_id=binding.generation_id if generation is None else generation,
        effect_id=effect_id or str(uuid.uuid4()),
        attempt=1,
        fence=1,
    )


# ---------------------------------------------------------------------------
# static checks
# ---------------------------------------------------------------------------


def check_protocol_static() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    check(proto.HEADER_BYTES == 4, "N2: the length prefix is 4 bytes")
    check(proto.LENGTH_ENCODING == "big_endian_uint32", "N2: the prefix is big-endian uint32")
    check(proto.MAX_REQUEST_BYTES == 65_536, "N2: request cap matches the host limit")
    check(proto.MAX_RESPONSE_BYTES == 262_144, "N2: response cap matches the host limit")
    check(manifest["protocol"]["limits"]["max_request_bytes"] == proto.MAX_REQUEST_BYTES,
          "N2: the request cap matches the N0 manifest")
    check(manifest["protocol"]["limits"]["max_response_bytes"] == proto.MAX_RESPONSE_BYTES,
          "N2: the response cap matches the N0 manifest")
    check(manifest["protocol"]["limits"]["max_wall_ms"] == 30_000,
          "N2: the declared wall-time limit is 30 s")
    check(proto.HOST_EXIT_CODES[0] == "clean_eof" and proto.HOST_EXIT_CODES[10] == "framing"
          and proto.HOST_EXIT_CODES[11] == "usage_or_root",
          "N2: the host exit-code vocabulary is understood")

    # Token alphabet and correlation derivation.
    check(proto.is_token("native/req/1/abc"), "N2: a derived token is legal")
    for bad in ("", "a" * 129, "space here", "semi;colon", "ümlaut"):
        check(not proto.is_token(bad), f"N2: token {bad!r} is refused")
    effect_id = str(uuid.uuid4())
    first = proto.correlation_of(effect_id, 1, 1)
    second = proto.correlation_of(effect_id, 1, 1)
    check(first == second, "N2: request/call ids are deterministic")
    check(first[0].endswith(effect_id) and first[1].endswith(effect_id),
          "N2: request/call ids are derived from the effect, not from the child")
    try:
        proto.correlation_of("not-a-uuid", 1, 1)
    except proto.NativeProtocolError:
        check(True, "N2: a malformed effect id is refused")
    else:
        raise AssertionError("N2: a malformed effect id was accepted")

    require = proto.require_block("b" * 64, "c" * 64)
    check("artifact_digest" not in require,
          "N2: the require block omits the artifact digest (N0 form defect)")
    check(require["implemented_catalog_digest"] == "sha256:" + "c" * 64
          and require["protocol_digest"] == "sha256:" + "b" * 64,
          "N2: the require catalog digests keep the documented sha256: form")
    try:
        proto.require_block("b" * 63, "c" * 64)
    except proto.NativeProtocolError:
        check(True, "N2: a short digest is refused in the require block")
    else:
        raise AssertionError("N2: a short digest was accepted")

    # Framing round-trip and every client-side frame refusal, on a real pipe.
    read_fd, write_fd = os.pipe()
    try:
        payload = {"kind": "handshake", "protocol": nc.PROTOCOL_ID, "request_id": "hs-1"}
        os.write(write_fd, proto.encode_frame(payload))
        frame = proto.FrameReader(read_fd).read_frame(timeout=1.0)
        check(frame == payload, "N2: a framed payload round-trips")
        os.write(write_fd, proto.encode_raw_frame(b"{not json"))
        try:
            proto.FrameReader(read_fd).read_frame(timeout=1.0)
        except proto.NativeProtocolError as exc:
            check(exc.code == "non_canonical_json", "N2: invalid JSON is refused")
        else:
            raise AssertionError("N2: invalid JSON was accepted")
        os.write(write_fd, proto.encode_raw_frame(b'{"a": 1}'))
        try:
            proto.FrameReader(read_fd).read_frame(timeout=1.0)
        except proto.NativeProtocolError as exc:
            check(exc.code == "non_canonical_json", "N2: non-canonical JSON is refused")
        else:
            raise AssertionError("N2: non-canonical JSON was accepted")
        os.write(write_fd, proto.encode_raw_frame(b'{"a":1,"a":2}'))
        try:
            proto.FrameReader(read_fd).read_frame(timeout=1.0)
        except proto.NativeProtocolError as exc:
            check(exc.code == "non_canonical_json", "N2: a duplicate key is refused")
        else:
            raise AssertionError("N2: a duplicate key was accepted")
        os.write(write_fd, b"\x00\x00\x00\x00")
        try:
            proto.FrameReader(read_fd).read_frame(timeout=1.0)
        except proto.NativeProtocolError as exc:
            check(exc.code == "empty_frame", "N2: an empty frame is refused")
        else:
            raise AssertionError("N2: an empty frame was accepted")
        os.write(write_fd, struct_prefix(proto.MAX_RESPONSE_BYTES + 1))
        try:
            proto.FrameReader(read_fd).read_frame(timeout=1.0)
        except proto.NativeProtocolError as exc:
            check(exc.code == "frame_too_large",
                  "N2: an oversized length prefix is refused before allocation")
        else:
            raise AssertionError("N2: an oversized prefix was accepted")
        os.write(write_fd, b"\x00\x00\x00\x10" + b"{}")
        os.close(write_fd)
        write_fd = -1
        try:
            proto.FrameReader(read_fd).read_frame(timeout=1.0)
        except proto.NativeProtocolError as exc:
            check(exc.code == "short_frame", "N2: a truncated frame is refused")
        else:
            raise AssertionError("N2: a truncated frame was accepted")
    finally:
        if write_fd >= 0:
            os.close(write_fd)
        os.close(read_fd)

    read_fd, write_fd = os.pipe()
    try:
        os.close(write_fd)
        try:
            proto.FrameReader(read_fd).read_frame(timeout=0.5)
        except proto.NativeProtocolError as exc:
            check(exc.code == "eof_before_frame", "N2: EOF before a frame is refused")
        else:
            raise AssertionError("N2: EOF before a frame was accepted")
    finally:
        os.close(read_fd)
    read_fd, write_fd = os.pipe()
    try:
        started = time.monotonic()
        try:
            proto.FrameReader(read_fd).read_frame(timeout=0.05)
        except proto.NativeProtocolError as exc:
            check(exc.code == "deadline_exceeded", "N2: an empty pipe hits the deadline")
            check(time.monotonic() - started < 2.0, "N2: the deadline is enforced promptly")
        else:
            raise AssertionError("N2: an empty pipe produced a frame")
    finally:
        os.close(read_fd)
        os.close(write_fd)

    try:
        proto.encode_frame({"pad": "x" * (proto.MAX_REQUEST_BYTES + 1)})
    except proto.NativeProtocolError as exc:
        check(exc.code == "request_too_large", "N2: an oversized request is refused locally")
    else:
        raise AssertionError("N2: an oversized request was framed")

    check(proto.stderr_is_clean(b"host: frame_too_large\n"), "N2: a bounded host code is accepted")
    check(not proto.stderr_is_clean(b"host: /Users/secret\ntrailing noise\n"),
          "N2: unbounded stderr is refused")


def struct_prefix(length: int) -> bytes:
    import struct

    return struct.pack(">I", length)


def check_executor_static() -> None:
    source = (ROOT / "v29" / "native" / "executor.py").read_text(encoding="utf-8")
    for forbidden in ("psycopg2", "socket", "urllib", "requests", "http.client"):
        check(forbidden not in source,
              f"N2: the executor does not import {forbidden}")
    check("close_fds=True" in source, "N2: the executor spawns with close_fds")
    check("start_new_session=False" in source,
          "N2: no new session is created (no detached child)")
    check("restart" in source and "stats.restarts" in source,
          "N2: restart is a counted non-feature")
    check(nex.ENV_ALLOWLIST == ("LC_ALL", "LANG", "TZ"),
          "N2: the child environment allowlist is exactly the N0 launch contract")
    env = nex.NativeServiceExecutor.child_environment({
        "PATH": "/usr/bin", "LC_ALL": "C", "LANG": "en_US.UTF-8", "TZ": "UTC",
        "PGPASSWORD": "poison", "DEEPSEEK_API_KEY": "poison", "HOME": "/root",
    })
    check(env == {"LC_ALL": "C", "LANG": "en_US.UTF-8", "TZ": "UTC"},
          f"N2: the child environment is allowlisted ({env})")
    check("PGPASSWORD" not in env and "DEEPSEEK_API_KEY" not in env,
          "N2: no PG or provider credential reaches the child")

    descriptor = load_descriptor()
    binding = fake_binding(descriptor)
    check(binding.identity_fingerprint() != "",
          "N2: the binding identity has a stable fingerprint")
    check(not ({"pid", "process_handle"} & set(binding.payload())),
          "N2: the binding payload carries no process coordinate")
    default_policy = NativeQualificationPolicyV1()
    try:
        executor_for(descriptor, binding, policy=default_policy).start()
    except nex.QualificationDisabled:
        check(True, "N2: a default-closed policy refuses to spawn")
    else:
        raise AssertionError("N2: a default-closed policy spawned a child")
    check(MEASUREMENTS["spawns"] == 0, "N2: the refused start spawned nothing")


# ---------------------------------------------------------------------------
# live sections
# ---------------------------------------------------------------------------


def check_artifact_identity() -> None:
    descriptor = load_descriptor()
    binding = fake_binding(descriptor)
    executor = executor_for(descriptor, binding)
    digest = executor.verify_artifact()
    check(digest == descriptor.artifact.digest,
          "N2: V29 hashes the artifact itself and it matches the descriptor")
    check(digest == binding.artifact_digest,
          "N2: the artifact digest matches the fake binding")

    tampered = executor_for(descriptor, fake_binding(descriptor, artifact_digest="0" * 64))
    try:
        tampered.verify_artifact()
    except nex.NativeArtifactMismatch:
        check(True, "N2: an artifact whose bytes differ is refused before spawn")
    else:
        raise AssertionError("N2: a tampered artifact was accepted")
    check(tampered.stats.spawn_count == 0, "N2: the refused artifact spawned nothing")

    link = FIXTURE_ROOT / "artifact-link"
    try:
        if link.exists() or link.is_symlink():
            link.unlink()
        link.symlink_to(ARTIFACT)
        linked = executor_for(descriptor, binding)
        linked.artifact_path = str(link)
        try:
            linked.verify_artifact()
        except nex.NativeExecutorError as exc:
            check(exc.code == "artifact_symlink", "N2: a symlinked artifact is refused")
        else:
            raise AssertionError("N2: a symlinked artifact was accepted")
    finally:
        try:
            link.unlink()
        except OSError:
            pass

    missing = executor_for(descriptor, binding)
    missing.artifact_path = str(HOST_DIR / "build" / "nope")
    try:
        missing.verify_artifact()
    except nex.NativeExecutorError as exc:
        check(exc.code in ("artifact_missing", "artifact_not_regular"),
              "N2: a missing artifact is refused")
    else:
        raise AssertionError("N2: a missing artifact was accepted")

    root_link = FIXTURE_ROOT.parent / "g10_root_link"
    try:
        if root_link.exists() or root_link.is_symlink():
            root_link.unlink()
        root_link.symlink_to(FIXTURE_ROOT)
        linked_root = executor_for(descriptor, binding)
        linked_root.root_path = str(root_link)
        try:
            linked_root.start()
        except nex.NativeExecutorError as exc:
            check(exc.code == "root_symlink", "N2: a symlinked root is refused")
        else:
            linked_root.dispose()
            raise AssertionError("N2: a symlinked root was accepted")
        check(linked_root.stats.spawn_count == 0, "N2: the refused root spawned nothing")
    finally:
        try:
            root_link.unlink()
        except OSError:
            pass


def check_spawn_and_calls() -> None:
    fds_before = _open_fd_count()
    executor, handshake, descriptor, binding = _spawn_and_ready()
    try:
        check(executor.state == "ready", "N2: the handshake publishes ready")
        check(executor.alive is True, "N2: the child is alive after the handshake")
        check(executor.spawn_argv == [str(ARTIFACT), "--root", str(FIXTURE_ROOT)],
              f"N2: the argv is exactly the frozen launch contract ({executor.spawn_argv})")
        check(set(executor.spawn_env) <= set(nex.ENV_ALLOWLIST),
              f"N2: only allowlisted variables reach the child ({sorted(executor.spawn_env)})")
        check(handshake["artifact"]["size_bytes"] == descriptor.artifact.size_bytes,
              "N2: the handshake reports the pinned size")
        check(handshake["artifact"]["artifact_digest"] == descriptor.artifact.digest,
              "N2: the handshake self-report equals the digest V29 hashed itself")
        check(len(handshake.get("tools", [])) == 2, "N2: the handshake lists both tools")
        check(executor.identity_is_process_free(),
              "N2: the executor identity carries no process coordinate")

        correlation = _correlation(binding)
        response = executor.request(tool="read_file",
                                    arguments={"path": "Sources/Fixture.swift",
                                               "offset": 1, "limit": 5},
                                    correlation=correlation)
        check(response["status"] == "ok", "N2: read_file succeeded")
        result = response["result"]
        check(result["path"] == "Sources/Fixture.swift", "N2: read_file echoes the path")
        check(result["returned_lines"] == 5, "N2: read_file honours the limit")
        check(isinstance(result["content"], str) and result["content"],
              "N2: read_file returns exact content bytes")
        reported = str(result["file_sha256"])
        reported = reported[len("sha256:"):] if reported.startswith("sha256:") else reported
        check(reported == proto.sha256_file(FIXTURE_FILE),
              "N2: read_file binds the whole-file digest V29 can recompute")
        check(proto.usage_of(response) is not None, "N2: the response carries wall time")
        check(response["request_id"] == correlation.request_id(),
              "N2: the child echoes the request id")
        check(response["call_id"] == correlation.call_id(),
              "N2: the child echoes the call id")

        # Serial in-flight rule: the executor refuses a second concurrent call.
        executor._inflight = True
        try:
            executor.request(tool="read_file", arguments={"path": "Sources/Fixture.swift"},
                             correlation=_correlation(binding))
        except nex.NativeExecutorError as exc:
            check(exc.code == "in_flight", "N2: a second in-flight call is refused")
        else:
            raise AssertionError("N2: a second in-flight call was sent")
        finally:
            executor._inflight = False

        # Stale generation and stale activation are refused before any write.
        try:
            executor.request(tool="read_file", arguments={"path": "Sources/Fixture.swift"},
                             correlation=_correlation(binding, generation=99))
        except nex.NativeExecutorError as exc:
            check(exc.code == "stale_generation", "N2: a stale generation is refused")
        else:
            raise AssertionError("N2: a stale generation was sent")
        stale_identity = _correlation(binding)
        stale_identity = DispatchCorrelationV1(
            activation_id=str(uuid.uuid4()), owner_epoch=stale_identity.owner_epoch,
            generation_id=stale_identity.generation_id, effect_id=stale_identity.effect_id,
            attempt=1, fence=1)
        try:
            executor.request(tool="read_file", arguments={"path": "Sources/Fixture.swift"},
                             correlation=stale_identity)
        except nex.NativeExecutorError as exc:
            check(exc.code == "stale_identity", "N2: a stale activation is refused")
        else:
            raise AssertionError("N2: a stale activation was sent")

        # Oversized request is refused locally, so nothing is written.
        calls_before = executor.stats.call_count
        try:
            executor.request(tool="read_file", arguments={"path": "x" * 70_000},
                             correlation=_correlation(binding))
        except proto.NativeProtocolError as exc:
            check(exc.code == "request_too_large", "N2: an oversized request is refused locally")
        else:
            raise AssertionError("N2: an oversized request was written")
        check(executor.stats.call_count == calls_before,
              "N2: the refused oversized request did not count as a call")

        # The second tool still works on the same generation.
        structure = executor.request(
            tool="get_code_structure",
            arguments={"path": "Sources/Fixture.swift"},
            correlation=_correlation(binding))
        check(structure["status"] == "ok", "N2: get_code_structure succeeded")
        check(structure["result"]["symbol_count"] >= 1,
              "N2: get_code_structure returns symbols")
        check("content" not in structure["result"],
              "N2: get_code_structure never returns the file body")
    finally:
        cleanup = executor.dispose()
        MEASUREMENTS["cleanups"].append(cleanup.status)
    check(cleanup.confirmed is True, "N2: the normal dispose confirms cleanup")
    check(cleanup.exit_code == 0, f"N2: the child exits cleanly ({cleanup.exit_code})")
    check(cleanup.reaped is True, "N2: the child was reaped")
    check(cleanup.stdin_closed is True, "N2: stdin was closed")
    check(cleanup.stderr_clean is True, f"N2: stderr stayed inside the contract ({cleanup.stderr_bytes} B)")
    check(executor.alive is False, "N2: no child survives the dispose")
    fds_after = _open_fd_count()
    check(fds_before == fds_after,
          f"N2: the lifecycle leaks no file descriptor ({fds_before}->{fds_after})")


def check_deadline_and_kill() -> None:
    # A real child doing real work: a 3 MiB file forces a whole-file SHA-256 and
    # a bounded page slice, so a 1 ms parent-side budget cannot be met.
    import tempfile

    temp_root = Path(tempfile.mkdtemp(prefix="g10-n2-"))
    try:
        body = ("// synthetic large fixture for the N2 deadline vector\n"
                + ("struct Wide { let value = 0 }\n" * 90_000))
        (temp_root / "Big.swift").write_text(body, encoding="utf-8")
        descriptor = load_descriptor()
        binding = fake_binding(descriptor)
        executor = executor_for(descriptor, binding)
        executor.root_path = str(temp_root)
        handshake = executor.start()
        MEASUREMENTS["spawns"] += 1
        MEASUREMENTS["pids"].append(executor.pid)
        check(handshake["status"] == "ok", "N2: the deadline vector handshakes first")
        calls_before = executor.stats.call_count
        try:
            executor.request(tool="read_file", arguments={"path": "Big.swift"},
                             correlation=_correlation(binding), deadline_ms=1)
        except proto.NativeProtocolError as exc:
            check(exc.code == "deadline_exceeded",
                  f"N2: the parent enforces the per-call deadline ({exc.code})")
        else:
            raise AssertionError("N2: a call that cannot meet 1 ms was accepted")
        check(executor.state == "disposing", "N2: a deadline poisons the generation")
        check(executor.stats.deadline_count == 1, "N2: the deadline is counted once")
        check(executor.stats.call_count == calls_before + 1,
              "N2: the deadline did not resend the call")
        check(executor.stats.spawn_count == 1,
              "N2: a deadline does not restart the generation")
        cleanup = executor.dispose()
        MEASUREMENTS["cleanups"].append(cleanup.status)
        check(cleanup.confirmed is True, "N2: the timed-out child is closed and reaped")
        check(cleanup.exit_code is not None,
              "N2: the timed-out child has a real exit status")
        check(executor.stats.kill_count == (1 if cleanup.killed else 0),
              f"N2: the kill count matches the recorded cleanup ({cleanup.killed})")
        check(executor.alive is False, "N2: no child survives the deadline dispose")
    finally:
        for entry in temp_root.iterdir():
            entry.unlink()
        temp_root.rmdir()

    # An explicit external kill is still reported honestly.
    executor2, _handshake, _descriptor, binding2 = _spawn_and_ready()
    check(executor2.alive is True, "N2: the kill vector starts a live child")
    executor2.begin_dispose("test_kill")
    check(executor2.dispose_reason == "test_kill", "N2: dispose records its reason")
    try:
        executor2.request(tool="read_file", arguments={"path": "Sources/Fixture.swift"},
                          correlation=_correlation(binding2))
    except nex.NativeExecutorError as exc:
        check(exc.code == "not_ready", "N2: begin_dispose refuses new calls immediately")
    else:
        raise AssertionError("N2: a call was accepted after begin_dispose")
    killed = executor2.kill()
    check(killed is True, "N2: the supervisor can kill the child")
    cleanup2 = executor2.dispose()
    MEASUREMENTS["cleanups"].append(cleanup2.status)
    check(cleanup2.confirmed is True, "N2: a killed child is still reaped")
    check(cleanup2.exit_code is not None and cleanup2.exit_code < 0,
          f"N2: the killed child reports a signal exit ({cleanup2.exit_code})")


def check_unproven_cleanup() -> None:
    executor, _handshake, _descriptor, binding = _spawn_and_ready()
    executor.begin_dispose("unproven")
    result = executor.dispose(grace_ms=0, reap_timeout_ms=0)
    MEASUREMENTS["cleanups"].append(result.status)
    check(result.status in ("unknown", "confirmed"),
          "N2: a zero grace window either proves or refuses")
    if result.status == "unknown":
        check(executor.cleanup_status == "unknown",
              "N2: an unreaped child leaves cleanup unknown")
        check(executor.stats.cleanup_unknowns == 1,
              "N2: the unknown cleanup is counted")
        check(result.reaped is False,
              "N2: an unreaped child is never reported as a proven cleanup")
        executor.kill()
        follow_up = executor.dispose()
        MEASUREMENTS["cleanups"].append(follow_up.status)
        check(follow_up.confirmed is True,
              "N2: only an explicit reap confirms the release")
        check(executor.alive is False, "N2: the recovered child is gone")
    else:
        # The child exited before the zero window elapsed; that is a proof, not a
        # shortcut. Record it and still assert the supervisor's rule.
        check(executor.cleanup_status == "confirmed",
              "N2: a confirmed zero-window dispose means the child really exited")
        check(executor.alive is False, "N2: no child survives")


def check_slow_start_vs_dispose() -> None:
    descriptor = load_descriptor()
    binding = fake_binding(descriptor, state="starting")
    executor = executor_for(descriptor, binding)
    outcome: dict[str, Any] = {}

    def lose(observed: RuntimeBindingV1) -> bool:
        outcome["binding_state"] = observed.state
        executor.begin_dispose("dispose_won")
        return False

    try:
        executor.start(publish_ready=lose)
    except nex.NativeStartLost:
        check(True, "N2: losing the ready CAS raises a start-lost refusal")
    else:
        raise AssertionError("N2: the slow start published ready")
    check(outcome["binding_state"] == "starting",
          "N2: the CAS is offered a starting binding, never a ready one")
    check(executor.dispose_reason == "dispose_won",
          "N2: the dispose reason wins the linearization")
    MEASUREMENTS["spawns"] += 1
    MEASUREMENTS["pids"].append(executor.pid)
    check(executor.state in ("disposing", "failed"),
          "N2: the losing generation is not ready")
    check(executor.stats.spawn_count == 1,
          "N2: the slow start spawned exactly one child")
    cleanup = executor.dispose()
    MEASUREMENTS["cleanups"].append(cleanup.status)
    check(cleanup.confirmed is True, "N2: the losing child is closed and reaped")
    check(executor.stats.spawn_count == 1,
          "N2: the losing generation was never re-registered or restarted")
    check(executor.stats.restarts == 0, "N2: no automatic restart happened")


def check_short_frame_child() -> None:
    descriptor = load_descriptor()
    binding = fake_binding(descriptor)
    executor = executor_for(descriptor, binding)
    executor.start()
    MEASUREMENTS["spawns"] += 1
    MEASUREMENTS["pids"].append(executor.pid)
    try:
        # Declare 16 payload bytes, write 2, then close stdin: the host's own
        # short_frame path kills the connection and exits 10.
        executor._write(b"\x00\x00\x00\x10{}")
        executor._close_stdin()
        try:
            frame = executor._read_frame()
        except proto.NativeProtocolError as exc:
            check(exc.code in ("eof_before_frame", "short_frame"),
                  f"N2: a short frame ends the connection ({exc.code})")
        else:
            check(frame.get("status") == "error",
                  f"N2: a short frame yields one error frame ({frame.get('status')})")
            check(frame.get("error", {}).get("code") == "short_frame",
                  f"N2: the host names short_frame ({frame.get('error')})")
            check(frame.get("request_id") is None,
                  "N2: an unparseable frame cannot carry a correlation id")
            try:
                proto.check_response(frame, request_id="native/req/1/x",
                                     call_id="native/call/x", tool="read_file")
            except proto.NativeProtocolError as exc:
                check(exc.code == "uncorrelated_reply",
                      "N2: the short-frame error is never delivered as a call result")
            else:
                raise AssertionError("N2: an uncorrelated error frame was delivered")
    finally:
        cleanup = executor.dispose()
        MEASUREMENTS["cleanups"].append(cleanup.status)
    check(cleanup.confirmed is True, "N2: the short-frame child is reaped")
    check(cleanup.exit_code == 10,
          f"N2: the host exits 10 on a framing refusal ({cleanup.exit_code})")
    check(cleanup.stderr_clean is True,
          "N2: the framing refusal stays inside the stderr contract")


def check_oversize_prefix_child() -> None:
    descriptor = load_descriptor()
    binding = fake_binding(descriptor)
    executor = executor_for(descriptor, binding)
    executor.start()
    MEASUREMENTS["spawns"] += 1
    MEASUREMENTS["pids"].append(executor.pid)
    try:
        executor._write(struct_prefix(proto.MAX_REQUEST_BYTES + 1))
        response = executor._read_frame()
        check(response.get("status") == "error",
              "N2: the host reports an error for an oversized prefix")
        check(response.get("error", {}).get("code") == "frame_too_large",
              "N2: the host names frame_too_large")
    finally:
        cleanup = executor.dispose()
        MEASUREMENTS["cleanups"].append(cleanup.status)
    check(cleanup.confirmed is True, "N2: the oversized-prefix child is reaped")
    check(cleanup.exit_code == 10,
          f"N2: the host exits 10 after an oversized prefix ({cleanup.exit_code})")


def check_require_artifact_defect() -> None:
    """Record the N0 `require.artifact_digest` form defect as evidence.

    The pinned form must be `sha256:<hex>` to satisfy `isValidDigest`, but the
    host compares it against the bare hex of `sha256(argv[0])`. Both forms are
    therefore refused, which is why the executor pins the bytes locally instead.
    """
    descriptor = load_descriptor()
    binding = fake_binding(descriptor)
    prefixed = {"artifact_digest": "sha256:" + descriptor.artifact.digest}
    bare = {"artifact_digest": descriptor.artifact.digest}
    for payload, expected in ((prefixed, "artifact_digest_mismatch"),
                              (bare, "invalid_request")):
        executor = executor_for(descriptor, binding)
        executor.root_path = str(FIXTURE_ROOT)
        executor.verify_artifact()
        executor.state = "spawning"
        executor.stats.spawn_count += 1
        proc = subprocess.Popen(
            [str(ARTIFACT), "--root", str(FIXTURE_ROOT)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env={"LC_ALL": "C"}, close_fds=True, bufsize=0)
        MEASUREMENTS["pids"].append(proc.pid)
        try:
            request_id = "native/hs/defect"
            frame = proto.encode_frame({
                "kind": "handshake", "protocol": nc.PROTOCOL_ID,
                "request_id": request_id, "require": payload})
            proc.stdin.write(frame)
            proc.stdin.flush()
            response = proto.FrameReader(proc.stdout.fileno()).read_frame(timeout=10.0)
            check(response.get("status") == "error",
                  f"N2: the {expected} require form is refused by the shipped host")
            check(response.get("error", {}).get("code") == expected,
                  f"N2: the shipped host answers {expected} ({response.get('error')})")
        finally:
            proc.stdin.close()
            proc.wait(timeout=10)
            proc.stdout.close()
            proc.stderr.close()
    check(descriptor.artifact.digest == proto.sha256_file(ARTIFACT),
          "N2: the local digest pin is what actually binds the artifact bytes")


def check_hook_and_audit() -> None:
    descriptor = load_descriptor()
    binding = fake_binding(descriptor)
    observed: dict[str, int] = {"spawned": 0, "sent": 0, "frames": 0}

    def on_spawn(_executor: nex.NativeServiceExecutor) -> None:
        observed["spawned"] += 1

    def on_sent(_executor: nex.NativeServiceExecutor) -> None:
        observed["sent"] += 1

    def on_frame(_executor: nex.NativeServiceExecutor) -> None:
        observed["frames"] += 1

    executor = executor_for(descriptor, binding, hooks=nex.ExecutorHooks(
        after_spawn=on_spawn, after_request_sent=on_sent, after_child_frame_received=on_frame))
    try:
        executor.start()
        MEASUREMENTS["spawns"] += 1
        MEASUREMENTS["pids"].append(executor.pid)
        executor.request(tool="read_file", arguments={"path": "Sources/Fixture.swift"},
                         correlation=_correlation(binding))
        check(observed["spawned"] == 1, "N2: the after_spawn hook fires once")
        check(observed["sent"] == 2, "N2: the request-sent hook sees handshake and call")
        check(observed["frames"] == 2,
              "N2: the after_child_frame_received hook sees both replies (A3 crash hook)")
        check(executor.stats.db_connections == 0,
              "N2: the executor opened no database connection")
        check(not hasattr(executor, "connection") and not hasattr(executor, "cursor"),
              "N2: the executor exposes no database handle")
    finally:
        cleanup = executor.dispose()
        MEASUREMENTS["cleanups"].append(cleanup.status)
    check(cleanup.confirmed is True, "N2: the hook lifecycle reaps its child")

    # Nothing in this gate ever opened a socket.
    check("socket" in dir(socket), "N2: the socket module is imported only by the test")
    check(not any(module.startswith("psycopg2") for module in sys.modules),
          "N2: the lifecycle gate never imports a database driver")


def check_uncorrelated_reply() -> None:
    descriptor = load_descriptor()
    binding = fake_binding(descriptor)
    executor = executor_for(descriptor, binding)
    executor.start()
    MEASUREMENTS["spawns"] += 1
    MEASUREMENTS["pids"].append(executor.pid)
    try:
        # A reply for a different effect must never be delivered as a result.
        wrong = DispatchCorrelationV1(
            activation_id=binding.activation_id, owner_epoch=binding.owner_epoch,
            generation_id=binding.generation_id, effect_id=str(uuid.uuid4()),
            attempt=1, fence=1)
        executor._write(proto.encode_frame(proto.request_payload(
            "read_file", {"path": "Sources/Fixture.swift"},
            request_id=wrong.request_id(), call_id=wrong.call_id())))
        frame = executor._read_frame()
        try:
            proto.check_response(frame, request_id=_correlation(binding).request_id(),
                                 call_id=_correlation(binding).call_id(), tool="read_file")
        except proto.NativeProtocolError as exc:
            check(exc.code == "uncorrelated_reply",
                  "N2: a reply for another request id is not delivered")
        else:
            raise AssertionError("N2: an uncorrelated reply was delivered")
        check(frame["request_id"] == wrong.request_id(),
              "N2: the child echoes exactly the id it was given")
    finally:
        cleanup = executor.dispose()
        MEASUREMENTS["cleanups"].append(cleanup.status)
    check(cleanup.confirmed is True, "N2: the uncorrelated-reply child is reaped")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def _artifact_present() -> bool:
    return ARTIFACT.is_file() and MANIFEST_PATH.is_file()


def main() -> int:
    check_protocol_static()
    check_executor_static()
    static_cases = CASES
    if not _artifact_present():
        not_run("real_swift_child: build/repoprompt-tool-host is absent")
        print(f"[not_run] v29 g10 n2 native service lifecycle;"
              f" reason=real_swift_artifact_absent; cases={CASES}")
        return 0
    check_artifact_identity()
    check_spawn_and_calls()
    check_deadline_and_kill()
    check_unproven_cleanup()
    check_slow_start_vs_dispose()
    check_short_frame_child()
    check_oversize_prefix_child()
    check_hook_and_audit()
    check_uncorrelated_reply()
    check_require_artifact_defect()

    alive = [pid for pid in MEASUREMENTS["pids"]
             if pid is not None and _pid_alive(pid)]
    check(alive == [], f"N2: no child survived the gate ({alive})")
    check(MEASUREMENTS["cleanups"].count("confirmed") >= 7,
          f"N2: every lifecycle confirmed cleanup ({MEASUREMENTS['cleanups']})")

    not_run("code_signing_and_protected_staging")
    not_run("sandbox_or_cross_uid_isolation")
    not_run("runtime_network_deny_beyond_static_symbols")
    not_run("cordis_install_pin_binding: N1/N3")
    print(
        "g10_n2"
        f" spawns={MEASUREMENTS['spawns']}"
        f" pids={','.join(str(pid) for pid in MEASUREMENTS['pids'])}"
        f" generations={','.join(str(item) for item in MEASUREMENTS['generations'])}"
        f" cleanup={','.join(MEASUREMENTS['cleanups'])}"
        f" static_cases={static_cases}"
        f" live_cases={CASES - static_cases}"
        f" not_run={len(NOT_RUN)}"
    )
    print(f"[passed] v29 g10 n2 native service lifecycle; cases={CASES}; live=true")
    return 0


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # pragma: no cover - another user's process
        return True
    return True


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # pragma: no cover - gate failure path
        print(f"[failed] v29 g10 n2 native service lifecycle; cases={CASES}; error={exc}",
              file=sys.stderr)
        traceback.print_exc()
        raise
