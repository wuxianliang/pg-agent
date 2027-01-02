#!/usr/bin/env python3
"""V29 G8-A A3 joint gate (Phase 2: real native tools, offline transport).

Run with ``uv run --frozen python v29/tests/test_g8_joint.py``; exit code 0 means
every case passed.  Nothing here opens a provider socket: the model lane is the
real V25/B3-M owner custody with a scripted SSE transport, and every other seam
is real:

* ``g8-local-agent`` scratch PostgreSQL (steps 1–25, 29, 30, 31, 32, 33);
* the N1 native service install (approve -> enable -> install -> activate) and
  the real ``repoprompt-tool-host`` Swift child over the synthetic read-only
  ``g10_workspace``;
* the N3 ``NativeToolGateway`` for the ``native_tool`` lane and the V25
  projection for the ``v25_model`` lane;
* the S6 sink, S5 terminal seal, S3 reader and the A1 ``ControlServer`` /
  A1-read ``LocalStreamHTTP`` loopback endpoints that the BFF consumes.

The happy run proves: both pinned tools are called once in one run; the two
native bindings publish ready and settle exactly once with matching receipt
digests; the two tool results reach the next model request; the final answer is
three distinct upstream deltas with one commit each; a *new* reader resumes from
the saved cursor after a disconnect and sees the tail plus the terminal marker;
reconnect adds zero start/attempt/send and never cancels; the A1/A1-read HTTP
surfaces serve the same facts while ``POST /start`` is never called.

The crash run proves: the real ``after_child_frame_received`` hook kills the
Swift child, the effect is recorded ``unknown`` with no success receipt and no
resend, the run becomes ``blocked_unknown``, and dispose revokes/releases both
bindings with reaped children and an unchanged FD count.

``not_run``: real DeepSeek and the browser leg are the controlled parent's
(``g8_deepseek_live --real-provider-live --joint``); this gate never performs
them.
"""
from __future__ import annotations

import ast
import hashlib
import http.client
import inspect
import json
import sys
import threading
import uuid
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import g8_joint_fixture as fx  # noqa: E402
import v29.migrations as migrations  # noqa: E402
from v29.native import contracts as native_contracts  # noqa: E402
from v29.runtime import local_agent  # noqa: E402
from v29.runtime.deepseek_adapter import (  # noqa: E402
    PINNED_FIXTURE_PATH,
    PROVIDER_MODEL,
    TOOL_SCHEMAS,
    TOOL_SLOTS,
)
from v29.runtime.effect_lanes import EffectLaneError, LanePins, PinnedEffectLaneResolver  # noqa: E402
from v29.runtime.native_tool_gateway import NativeToolGateway  # noqa: E402
from v29.streams.cursor import decode_cursor  # noqa: E402
from v29.streams.payload_store import ImmutableByteStore  # noqa: E402

CASES = 0
FIXTURE_MODULE = Path(__file__).resolve().parent / "g8_joint_fixture.py"
TEST_MODULE = Path(__file__).resolve()
JOINT_SPEC = ROOT / "v29" / "ui" / "copilotkit" / "tests" / "joint.spec.ts"
#: The fixture must stay socket-free; this gate may use loopback HTTP clients for
#: the A1/A1-read endpoints, but never a provider or process-spawning module.
FIXTURE_FORBIDDEN = frozenset({
    "socket", "ssl", "http", "urllib", "aiohttp", "requests", "httpx",
    "openai", "anthropic", "litellm", "subprocess",
})
TEST_FORBIDDEN = frozenset({
    "ssl", "aiohttp", "requests", "httpx", "openai", "anthropic", "litellm", "subprocess",
})
MODEL_TEXT_EVENT_KIND = "model_text_chunk/v1"
SLOT_READ = local_agent.TOOL_READ_FILE_SLOT
SLOT_STRUCTURE = local_agent.TOOL_CODE_STRUCTURE_SLOT


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def expect_raises(fn: Any, label: str) -> BaseException | None:
    global CASES
    CASES += 1
    try:
        fn()
    except BaseException as exc:  # noqa: BLE001 - the negative is the point
        return exc
    raise AssertionError(label)


# ---------------------------------------------------------------------------
# static surface
# ---------------------------------------------------------------------------


def _import_roots(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".", 1)[0])
    return roots


def _static() -> None:
    fixture_forbidden = sorted(_import_roots(FIXTURE_MODULE) & FIXTURE_FORBIDDEN)
    check(not fixture_forbidden,
          f"the fixture imports no network/process module: {fixture_forbidden}")
    test_forbidden = sorted(_import_roots(TEST_MODULE) & TEST_FORBIDDEN)
    check(not test_forbidden,
          f"the gate imports no provider/process module: {test_forbidden}")
    source = FIXTURE_MODULE.read_text(encoding="utf-8")
    check(".sleep(" not in source, "the joint fixture never sleeps; ordering is event based")
    check("phase1_fake" not in source, "Phase 2 no longer carries Phase 1 fake lanes")
    check("NativeToolGateway" in source, "the fixture composes the real N3 gateway")

    check(fx.PROFILE == "g8-local-agent", "the joint world runs the g8-local-agent profile")
    check(tuple(fx.REQUIRED_VERSIONS) == migrations.G8_LOCAL_AGENT_REQUIRED_VERSIONS,
          "the joint world requires the frozen g8-local-agent version set")
    check(fx.REQUIRED_VERSIONS[-5:] == (29, 30, 31, 32, 33),
          "the joint chain ends with model-text, terminal-seal and native service")
    check(37 not in fx.REQUIRED_VERSIONS, "the unknown probe 37 is not part of the profile")
    check(34 not in fx.REQUIRED_VERSIONS, "the g9 admission step 34 is not part of the old profile")
    check(dict(fx.RUN_BUDGET) == {"steps": 8}, "the joint run uses the frozen steps budget")

    manifest = json.loads(fx.NATIVE_MANIFEST_PATH.read_text(encoding="utf-8"))
    check(manifest["artifact"]["sha256"].endswith(fx.load_native_descriptor().artifact.digest),
          "the N0 manifest names the pinned artifact digest")
    check(manifest["artifact"]["size_bytes"] == fx.load_native_descriptor().artifact.size_bytes,
          "the N0 manifest pins the artifact size")
    check(fx.NATIVE_ARTIFACT_PATH.is_file(), "the pinned Swift artifact exists")
    check(fx.NATIVE_ARTIFACT_PATH.stat().st_size == manifest["artifact"]["size_bytes"],
          "the Swift artifact on disk matches the manifest size")
    descriptor = fx.load_native_descriptor()
    check(descriptor.implemented_catalog_digest
          == "e9103ad907fd27441d66bdd381f5945304b98443f5d331e43fd93432fa702c97",
          "the descriptor pins the implemented catalogue digest")
    check(descriptor.artifact.digest
          == "52069b753e85a7c18ee4ba0cf6f7fe5eabcc02a724b0d183e0ef307f7fb86218",
          "the descriptor pins the artifact digest")
    check({tool.slot for tool in descriptor.tools} == set(fx.NATIVE_SLOTS),
          "the native descriptor contributes exactly the two frozen slots")
    check(NativeToolGateway is not None and fx.JointNativeGateway.__mro__[1] is NativeToolGateway,
          "the fixture's gateway is the real N3 gateway")

    check(len(fx.DELTAS) == 3 and len(set(fx.DELTAS)) == 3,
          "the final round carries three distinct upstream deltas")
    check("".join(fx.DELTAS) == fx.FINAL_TEXT,
          "the final text is the exact concatenation of the upstream deltas")
    final_frames = [
        frame for frame in fx.script_for(fx.MARKER_TWO_TOOLS)[1]
        if frame.get("choices") and frame["choices"][0].get("delta", {}).get("content")
    ]
    check([frame["choices"][0]["delta"]["content"] for frame in final_frames]
          == list(fx.DELTAS),
          "the scripted final round emits exactly one frame per upstream delta")
    tool_round = fx.script_for(fx.MARKER_TWO_TOOLS)[0]
    calls = [
        call for frame in tool_round for choice in frame.get("choices", [])
        for call in choice.get("delta", {}).get("tool_calls", [])
    ]
    check({call["function"]["name"] for call in calls}
          == {fx.TOOL_NAME_READ, fx.TOOL_NAME_STRUCTURE},
          "the tool round asks for exactly the two pinned tools")
    check(len({call["id"] for call in calls}) == 2,
          "the two tool calls carry distinct call ids")
    check(all(json.loads(call["function"]["arguments"]) == {"path": PINNED_FIXTURE_PATH}
              for call in calls),
          "both tool calls use only the pinned path enum argument")
    check(TOOL_SLOTS == {fx.TOOL_NAME_READ: SLOT_READ,
                         fx.TOOL_NAME_STRUCTURE: SLOT_STRUCTURE},
          "the model tool names map to the two pinned slots")
    check({schema["function"]["parameters"]["properties"]["path"]["enum"][0]
           for schema in TOOL_SCHEMAS} == {PINNED_FIXTURE_PATH},
          "both tool schemas pin the single allowed path")
    check(PROVIDER_MODEL == "deepseek-flash", "the scripted frames carry the frozen model id")

    pins = LanePins.joint()
    check(pins.model == "v25_model" and pins.tool == "native_tool",
          "the A3 joint lane pins V25 model plus native tools")
    resolver = PinnedEffectLaneResolver({"run": pins})
    check(resolver.resolve("run", type("S", (), {"kind": "model_call"})()) == "v25_model",
          "the resolver routes model effects to the V25 lane")
    check(resolver.resolve("run", type("S", (), {"kind": "tool_call"})()) == "native_tool",
          "the resolver routes tool effects to the native lane")
    expect_raises(lambda: PinnedEffectLaneResolver({"run": LanePins.smoke()})
                  .resolve("run", type("S", (), {"kind": "tool_call"})()),
                  "a smoke pin refuses tool effects instead of guessing a lane")
    check(issubclass(EffectLaneError, RuntimeError),
          "an unresolved lane is a typed refusal")

    for method in ("drive", "release_chunk", "wait_chunk", "cursor_after", "status",
                   "evidence", "close"):
        check(callable(getattr(fx.JointLive, method, None)),
              f"JointLive exposes {method}()")
    signature = inspect.signature(fx.open_joint_live)
    check(list(signature.parameters)[:1] == ["transport"],
          "open_joint_live takes the injected transport first")
    check(inspect.signature(fx.run_joint_live).parameters["transport"] is not None,
          "run_joint_live keeps the transport-only injection")

    check(JOINT_SPEC.is_file(), "the A3-owned joint UI spec exists")
    spec = JOINT_SPEC.read_text(encoding="utf-8")
    for marker in ("G8A_JOINT_BFF", "G8A_JOINT_THREAD", "G8A_JOINT_CURSOR",
                   "G8A_JOINT_RUN", "v29r.", "loopback", "DEEPSEEK_API_KEY"):
        check(marker in spec, f"joint.spec.ts wires {marker!r}")
    check("/api/start" not in spec, "joint.spec.ts never calls /api/start")
    check("api/snapshot" in spec and "api/stream" in spec,
          "joint.spec.ts reads only the snapshot and stream surfaces")


# ---------------------------------------------------------------------------
# live helpers
# ---------------------------------------------------------------------------


def _http_json(base: str, path: str, token: str, timeout: float = 10.0) -> dict[str, Any]:
    from urllib.parse import urlparse

    parsed = urlparse(base)
    connection = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=timeout)
    try:
        connection.request("GET", path, headers={"Authorization": f"Bearer {token}"})
        response = connection.getresponse()
        raw = response.read()
        status = response.status
    finally:
        connection.close()
    check(status == 200, f"loopback GET {path} returned {status}: {raw[:200]!r}")
    payload = json.loads(raw.decode("utf-8"))
    check(isinstance(payload, dict), "the loopback DTO is an object")
    return payload


def _stream_http(live: fx.JointLive, cursor: str | None, limit: int = 8) -> dict[str, Any]:
    query = f"?limit={limit}"
    if cursor is not None:
        query += "&cursor=" + quote(cursor, safe="")
    return _http_json(live.stream_url, "/stream" + query, live.token)


def _stream_http_terminal(live: fx.JointLive, cursor: str | None, limit: int = 8,
                          tries: int = 12) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Follow the A1-read pages until the terminal tail is reported."""
    entries: list[dict[str, Any]] = []
    current = cursor
    payload: dict[str, Any] = {}
    for _ in range(tries):
        payload = _stream_http(live, current, limit)
        read = payload["read"]
        entries.extend(read["entries"])
        current = read["cursor"]
        if read["terminal"]:
            break
    return payload, entries


def _snapshot_http(live: fx.JointLive) -> dict[str, Any]:
    path = (f"/snapshot?session_id={live.session_id}&run_id={live.run_id}"
            f"&generation={live.generation}")
    return _http_json(live.control_url, path, live.token)


def _chunks(pages: list[Any]) -> list[Any]:
    return [chunk for page in pages for chunk in page.chunks]


def _native_evidence(evidence: Mapping[str, Any]) -> Mapping[str, Any]:
    native = evidence.get("native")
    check(isinstance(native, Mapping), "the evidence carries the native section")
    return native


def _happy_run() -> dict[str, Any]:
    transport = fx.ScriptedModelTransport()
    live = fx.open_joint_live(transport=transport)
    worker: threading.Thread | None = None
    try:
        # ---- the live handle exposes the real A1 endpoints -----------------
        check(live.control_url.startswith("http://127.0.0.1:"),
              "the control endpoint is loopback with a kernel-assigned port")
        check(live.stream_url.startswith("http://127.0.0.1:"),
              "the stream endpoint is loopback with a kernel-assigned port")
        check(len(live.token) >= 16, "one opaque local token guards both endpoints")
        check(live.thread_id == f"v29r.{live.session_id}.{live.run_id}.{live.generation}",
              "the browser thread id is the frozen v29r deep-link form")
        check(live.generation == 1, "the run starts at generation 1")
        status = live.status()
        check(status["control_start_calls"] == 0,
              "the HTTP control surface was never asked to start a run")
        check(status["run_status"] == "running", "the run is open before driving")
        check(live.counters()["starts"] == 1, "exactly one run exists")
        check(live.world.applied[-5:] == (29, 30, 31, 32, 33),
              "the live world applied the model-text, seal and native steps")
        ready = live.bindings()
        check(ready == [], "no native binding exists before the first dispatch")
        outcome: dict[str, Any] = {}

        def drive() -> None:
            try:
                outcome.update(live.drive())
            except BaseException as exc:  # noqa: BLE001 - surfaced below
                outcome["error"] = repr(exc)

        worker = threading.Thread(target=drive, daemon=True, name="g8-joint-happy")
        worker.start()
        check(live.wait_chunk(1, fx.LATCH_TIMEOUT_SECONDS),
              "the S6 sink committed chunk-1")
        status = live.status()
        check(status["stream"]["entries"] == 1,
              "chunk-1 is the only committed entry at the disconnect point")
        check(status["effects"]["tool"] == 2,
              "the model result emitted both tool effects")
        check(status["control_start_calls"] == 0,
              "reading the run status never starts anything")
        cursor_one = live.cursor_after(1)
        decoded = decode_cursor(cursor_one)
        check(decoded.after_global_seq == status["stream"]["global_seq"][0],
              "the saved cursor is positioned after chunk-1")
        check(status["cancel_requested"] is False, "the disconnect point is uncancelled")

        # ---- the A1-read HTTP page contains the same committed chunk -------
        first_http = _stream_http(live, None, limit=1)
        read = first_http["read"]
        check(first_http["ok"] is True and read["schema"] == "v29-stream-read/v1",
              "loopback /stream returns the frozen read DTO")
        check([(entry["delta_index"], entry["kind"]) for entry in read["entries"]]
              == [(1, MODEL_TEXT_EVENT_KIND)],
              "the HTTP page serves chunk-1 only")
        check(read["entries"][0]["text"] == fx.DELTAS[0],
              "the HTTP page carries the exact committed chunk-1 text")
        check(read["tail_state"] == "open" and read["terminal"] is False,
              "the HTTP page is an open, non-terminal prefix")
        from_cursor = _stream_http(live, cursor_one, limit=1)
        check(from_cursor["read"]["entries"] == [],
              "a cursor read returns no already-applied chunk")
        snapshot = _snapshot_http(live)
        check(snapshot["status"] == "running" and snapshot["terminal"] is False,
              "loopback /snapshot reports the authoritative running state")
        check(snapshot["cancel_requested"] is False,
              "the HTTP snapshot never reports a cancel")
        check(live.status()["control_start_calls"] == 0,
              "the browser-facing reads issued zero starts")

        # ---- disconnect (no reader/endpoint call), release chunk-2 ---------
        check(live.release_chunk(2) is True, "the latch releases chunk-2 on demand")
        check(live.wait_chunk(3, fx.LATCH_TIMEOUT_SECONDS),
              "chunks 2 and 3 committed while the client was disconnected")
        worker.join(timeout=fx.JOIN_TIMEOUT_SECONDS)
        check(not worker.is_alive(), "the drive finished")
        check("error" not in outcome, f"the drive raised: {outcome.get('error')}")
        check(outcome["run_status"] == "terminal_success" and outcome["terminal"] is True,
              f"the happy run reaches terminal_success ({outcome.get('run_status')})")
        check(outcome["steps"] == 4, "the run settles exactly four effects")
        evidence = live.evidence()
        check(evidence["blocked_unknown"] is False, "the happy run is not unknown")
        check(live.status()["control_start_calls"] == 0,
              "the whole run issued zero HTTP starts")

        # ---- reconnect from the original cursor ---------------------------
        before = live.counters()
        reader = fx.open_reader(live.world, live.run_id)
        pages, last = fx.read_pages(reader, live.principal, cursor=cursor_one, limit=1)
        tail = _chunks(pages)
        check([(chunk.delta_index, chunk.text) for chunk in tail]
              == [(2, fx.DELTAS[1]), (3, fx.DELTAS[2])],
              "the reconnect read returns the remaining deltas in order")
        check(last.terminal is True and last.tail_state == "terminal",
              "the reconnect read reaches the terminal tail")
        check(last.high_watermark == last.terminal_global_seq,
              "the terminal read reports the seal marker as its high watermark")
        after = live.counters()
        check(before == after,
              f"reconnect caused zero start/attempt/send growth: {before} != {after}")
        check(live.status()["cancel_requested"] is False,
              "reconnect leaves the cancel intent untouched")
        terminal_http, entries_http = _stream_http_terminal(live, cursor_one, limit=8)
        check([entry["delta_index"] for entry in entries_http] == [2, 3],
              "the HTTP reconnect returns chunks 2 and 3 once")
        check(terminal_http["read"]["terminal"] is True,
              "the HTTP reconnect reaches the terminal")
        check(terminal_http["read"]["high_watermark"]
              == terminal_http["read"]["terminal_global_seq"],
              "the HTTP terminal page reports the seal marker")
        check(live.status()["control_start_calls"] == 0,
              "the reconnect issued zero HTTP starts")
        terminal_snapshot = _snapshot_http(live)
        check(terminal_snapshot["terminal"] is True
              and terminal_snapshot["status"] == "terminal_success",
              "the terminal snapshot maps the sealed run")
        check(terminal_snapshot["effects"]["tool"] == 2
              and terminal_snapshot["effects"]["model"] == 2,
              "the terminal snapshot counts both model and both tool effects")
        check(terminal_snapshot["cancel_requested"] is False,
              "the terminal snapshot reports no cancel")
        full_http = _stream_http(live, None, limit=8)
        check("".join(entry["text"] or "" for entry in full_http["read"]["entries"])
              == fx.FINAL_TEXT,
              "the cache-less HTTP rebuild is the exact upstream delta concatenation")

        # ---- committed stream facts --------------------------------------
        entries = fx.entry_facts(live.world, live.run_id)
        check(len(entries) == 3, "three deltas produced exactly three stream entries")
        check([entry["delta_index"] for entry in entries] == [1, 2, 3],
              "the stream entry delta indexes are 1, 2, 3")
        seqs = [entry["global_seq"] for entry in entries]
        check(seqs == sorted(set(seqs)), "each delta advanced global_seq strictly")
        check(all(entry["event_kind"] == MODEL_TEXT_EVENT_KIND for entry in entries),
              "every entry is an effect-bound model_text_chunk event")
        check([entry["payload_digest"] for entry in entries]
              == [fx.text_sha256(delta) for delta in fx.DELTAS],
              "each entry references the digest of exactly one upstream delta")
        store = ImmutableByteStore(live.world.r2_root, run_id=live.run_id)
        for entry, delta in zip(entries, fx.DELTAS):
            raw = store.read(entry["payload_ref"], 0, entry["byte_length"])
            check(raw == delta.encode("utf-8"), "R2 holds the exact upstream delta bytes")
            check(hashlib.sha256(raw).hexdigest() == entry["payload_digest"],
                  "the R2 digest matches the entry reference")
        check(evidence["stream"]["entries"] == 3
              and evidence["stream"]["terminal"] is True,
              "the live evidence records three entries and the terminal")
        check(evidence["stream"]["composite_sha256"] == fx.text_sha256(fx.FINAL_TEXT),
              "the evidence carries the digest of the exact full answer")
        result = fx.run_view(live.world, live.run_id)["result"]
        check(isinstance(result, Mapping) and result.get("reason") == "final",
              "the terminal reason is the model's final answer")
        check(result["output"]["text"] == fx.FINAL_TEXT,
              "the recorded final text is the exact upstream delta concatenation")
        check(fx.stream_binding(live.world, live.run_id)["closed"] is True,
              "the terminal transition sealed the stream")

        # ---- native bindings and receipts --------------------------------
        native = _native_evidence(evidence)
        check(native["ready_after_start"] == 2,
              "both native bindings published ready before the first dispatch")
        check(native["descriptor"]["artifact_digest"]
              == "52069b753e85a7c18ee4ba0cf6f7fe5eabcc02a724b0d183e0ef307f7fb86218",
              "the settled bindings pin the N0 artifact digest")
        bindings = native["bindings"]
        check(len(bindings) == 2
              and {binding["slot"] for binding in bindings} == set(fx.NATIVE_SLOTS),
              "exactly two runtime bindings cover the two native slots")
        check(all(binding["state"] == "released" and binding["cleanup_status"] == "confirmed"
                  for binding in bindings),
              "dispose released both bindings with a proven cleanup")
        effect_bindings = native["effect_bindings"]
        check(len(effect_bindings) == 2, "exactly two native effect bindings exist")
        check({row["slot"] for row in effect_bindings} == set(fx.NATIVE_SLOTS),
              "the two effect bindings cover the two native slots")
        for row in effect_bindings:
            check(row["status"] == "succeeded", "each native effect succeeds")
            check(row["settled"] is True, "each native effect is settled once")
            check(row["binding_outcome_digest"] == row["effect_outcome_digest"]
                  and isinstance(row["effect_outcome_digest"], str)
                  and len(row["effect_outcome_digest"]) == 64,
                  "the binding receipt digest equals the Cordis effect digest")
        check(native["permits"] == 0, "no native settle permit survives the run")
        tool_rows = [row for row in live.effects() if row["kind"] == "tool_call"]
        check(len(tool_rows) == 2, "both pinned tools were called in the same run")
        check({row["input"]["key"] for row in tool_rows} == set(fx.NATIVE_SLOTS),
              "the two tool effects carry the two distinct native slots")
        check(len({row["input"]["pin_id"] for row in tool_rows}) == 2,
              "each tool effect is bound to its own pin")
        check({row["input"]["call_id"] for row in tool_rows}
              == {fx.READ_CALL_1, fx.STRUCTURE_CALL_1},
              "each tool effect keeps its own upstream call id")
        for row in tool_rows:
            check(row["status"] == "succeeded"
                  and row["outcome"]["class"] == "success"
                  and row["outcome"]["body"]["kind"] == "tool_call",
                  "each tool effect keeps one success tool receipt")
            check(row["outcome_digest"] == fx.canonical_digest(row["outcome"]),
                  "each tool receipt digest is the canonical digest of that receipt")
        gateway = native["gateway"]
        check(gateway["begin"] == 2 and gateway["ready"] == 2,
              "one binding was begun and published per native pin")
        check(gateway["spawn"] == 2 and gateway["host_calls"] == 2,
              "exactly two real Swift children served exactly two calls")
        check(gateway["settle_committed"] == 2 and gateway["settle_refused"] == 0,
              "both native settles committed without a refusal")
        check(gateway["resends"] == 0 and gateway["driver_settles"] == 0,
              "the native lane never resent and never used the legacy settle")
        check(native["releases"] == {"confirmed": 2, "unknown": 0},
              "both releases were confirmed, none unknown")
        children = native["children"]
        check(len(children) == 2
              and all(child["spawned"] == 1 and child["calls"] == 1 and child["reaped"]
                      and child["cleanup_status"] == "confirmed" for child in children),
              "both real children were spawned once, called once and reaped")
        check(native["fds_before"] == native["fds_after"],
              f"the run leaked no file descriptor ({native['fds_before']}"
              f"->{native['fds_after']})")

        # ---- the V25 model lane ------------------------------------------
        model_rows = [row for row in live.effects() if row["kind"] == "model_call"]
        check(len(model_rows) == 2, "the happy run has two model effects")
        for row in model_rows:
            check(row["status"] == "succeeded", "each model effect settles as success")
            receipts = fx.settle_receipt_count(
                live.world, fx.execution_for_effect(live.world, row["effect_id"],
                                                    row["attempt"]))
            check(receipts == 1, "each model effect has exactly one Cordis receipt")
            check(row["claim_owner"] is None,
                  "a settled model effect no longer holds a live claim owner")
            replay = live.world.projection.project_effect(
                live.run_id, row["effect_id"], dict(row["outcome"]["claim"]))
            check(replay.disposition == "replay",
                  "re-projecting a settled model effect replays the committed fact")
        trail = live.outcome["trail"]
        lane_trail = [item for item in trail if item.get("lane") == "v25_model"]
        check(len(lane_trail) == 2
              and all(item.get("projection") in {"committed", "replay"} for item in lane_trail),
              "every model effect reports a committed/replay projection")
        check(all(item.get("disposition") == "responded_ok" for item in lane_trail),
              "every model effect reports the provider outcome it settled")
        native_trail = [item for item in trail if item.get("lane") == "native_tool"]
        check(len(native_trail) == 2
              and all(item.get("settlement") == "withheld"
                      and item.get("driver_decision") == "continue"
                      for item in native_trail),
              "the worker never settles a native tool effect itself")
        check(live.world.driver.settle_calls == 0,
              "the lane worker performed zero legacy driver settlements")
        verified = evidence["model"]
        check(verified["receipts"] == 2, "both model effects have a receipt")
        check(verified["idle_before_send"] == 2 and verified["boundary_before_send"] == 2,
              "every model request was sent only on IDLE and after a committed boundary")
        check(verified["projections"] == ["replay", "replay"],
              "the post-run projection re-read is idempotent for both models")

        # ---- the next model request must carry both tool results ----------
        records = transport.requests_for(fx.MARKER_TWO_TOOLS)
        check(len(records) == 2, "the happy run issued exactly two model requests")
        check(records[0].has_tool_results is False, "the first request carries no tool result")
        check(records[1].has_tool_results is True, "the second request carries the tool results")
        check(sorted(records[1].tool_call_ids)
              == sorted([fx.READ_CALL_1, fx.STRUCTURE_CALL_1]),
              "the assistant history keeps both distinct tool call ids")
        payloads = {message["tool_call_id"]: json.loads(message["content"])
                    for message in records[1].tool_messages}
        check(set(payloads) == {fx.READ_CALL_1, fx.STRUCTURE_CALL_1},
              "the tool messages pair with the exact call ids")
        outputs = {row["input"]["call_id"]: row["outcome"]["body"]["result"]["output"]
                   for row in tool_rows}
        read_payload = payloads[fx.READ_CALL_1]
        check(read_payload["status"] == "ok" and read_payload["tool"] == SLOT_READ,
              "the read_file result reached the next model request")
        check(read_payload["sha256"] == fx.text_sha256(outputs[fx.READ_CALL_1]["content"]),
              "the read_file text digest in the next request is the committed output")
        check(any(symbol in outputs[fx.READ_CALL_1]["content"]
                  for symbol in fx.FIXTURE_SYMBOLS),
              "the real Swift read returned the synthetic workspace content")
        structure_payload = payloads[fx.STRUCTURE_CALL_1]
        check(structure_payload["status"] == "ok"
              and structure_payload["tool"] == SLOT_STRUCTURE,
              "the code-structure result reached the next model request")
        check(structure_payload.get("output_sha256")
              == fx.canonical_digest(outputs[fx.STRUCTURE_CALL_1]),
              "the structure digest in the next request is the committed Swift output")
        structure_symbols = {symbol["name"] for symbol in outputs[fx.STRUCTURE_CALL_1]["symbols"]}
        check({"HollowLantern", "quenchBaseline"} <= structure_symbols,
              "the real Swift code structure found the synthetic symbols")

        # ---- exactly-once negative (native entry, never the frozen writer) --
        victim = tool_rows[0]
        digest_before = victim["outcome_digest"]
        observed = live.gateway.probe(victim["effect_id"])
        check(observed.get("status") == "settled"
              and observed.get("outcome_digest") == digest_before,
              "the native receipt re-reads by the original effect identity")
        native_payload = {
            "v": 1, "effect_id": victim["effect_id"],
            "binding_id": effect_bindings[0]["binding_id"],
            "class": "success", "attempt": victim["attempt"], "fence": victim["fence"],
            "owner": victim["outcome"]["claim"]["owner"],
            "outcome": victim["outcome"]["body"]["result"],
        }
        second = fx.native_call(live.world.native_connection, "native_effect_settle",
                                native_payload)
        check(second.get("error", {}).get("code") in {"receipt_conflict", "stale_generation"},
              f"a second native settlement is refused after the release ({second})")
        after_refusal = [row for row in live.effects()
                         if row["effect_id"] == victim["effect_id"]]
        check(len(after_refusal) == 1
              and after_refusal[0]["outcome_digest"] == digest_before,
              "the refused second settlement changed no native receipt")
        forged = {"v": 1, "class": "success",
                  "claim": {"attempt": victim["attempt"], "fence": victim["fence"],
                            "owner": victim["outcome"]["claim"]["owner"]},
                  "body": {"kind": "tool_call",
                           "result": {"status": "ok", "output": {"forged": True},
                                      "usage": None}}}
        bypass = expect_raises(
            lambda: live.world.driver.settle(live.run_id, victim["effect_id"],
                                             dict(forged["claim"]), forged),
            "the frozen writer refuses a native-pinned effect")
        check(("native effect settlement requires native_effect_settle" in str(bypass))
              or ("did not commit" in str(bypass))
              or ("already_settled" in str(bypass)),
              f"the frozen writer refuses a native-pinned effect ({bypass})")
        return {"run_id": live.run_id, "evidence": evidence,
                "cursor": cursor_one, "stream_entries": len(entries)}
    finally:
        if worker is not None:
            worker.join(timeout=5)
        live.close()
        check(live.cleanup.get("scratch_destroyed") is True,
              "the live world destroyed its scratch cluster")
        check(live.cleanup.get("proof_ok") is True,
              f"the scratch cleanup proof is complete: {live.cleanup}")


class CrashControl:
    """Real crash injection plus the S6 gate is not used in this mode."""

    mode = "crash"

    def __init__(self) -> None:
        self.crashed = False

    def crash_after_child_frame(self, executor: Any) -> None:
        if self.crashed or executor.stats.call_count < 1:
            return
        self.crashed = True
        executor.kill()
        raise RuntimeError("injected_crash_after_child_frame")

    def evidence(self) -> dict[str, Any]:
        return {"crash_injected": self.crashed}


def _crash_run() -> dict[str, Any]:
    control = CrashControl()
    evidence: dict[str, Any] = {}
    fx.run_joint_live(transport=fx.ScriptedModelTransport(), evidence=evidence,
                      control=control)
    check(control.crashed is True, "the crash hook fired on the real child")
    check(evidence["run_status"] == "blocked_unknown"
          and evidence["blocked_unknown"] is True,
          f"the crash blocks the run instead of inventing a result ({evidence['run_status']})")
    check(evidence["terminal"] is False, "a crashed run is not terminal")
    check(evidence["effects"]["unknown"] == 1,
          "the crashed attempt is recorded as unknown")
    check(evidence["effects"]["tool_slots"] == [SLOT_READ],
          "the crash run owns its single scripted tool slot")
    native = _native_evidence(evidence)
    gateway = native["gateway"]
    check(gateway["settle_committed"] == 0 and gateway["settle_uncertain"] == 1,
          "the crash produced no success settlement, only one conservative unknown")
    check(gateway["resends"] == 0 and gateway["spawn"] == 2,
          "the crash was not converted into a resend or an extra child")
    check(gateway["host_calls"] == 1,
          f"exactly one frame reached a child ({gateway['host_calls']})")
    effect_bindings = native["effect_bindings"]
    check(len(effect_bindings) == 1,
          "only the dispatched tool effect was bound before the crash")
    check(effect_bindings[0]["status"] == "unknown",
          f"the crashed effect is recorded unknown ({effect_bindings[0]['status']})")
    check(effect_bindings[0]["settled"] is True,
          "the crashed attempt settled exactly once, conservatively")
    check(effect_bindings[0]["binding_outcome_digest"]
          == effect_bindings[0]["effect_outcome_digest"],
          "the unknown receipt digest matches its binding")
    children = native["children"]
    check(len(children) == 2 and all(child["reaped"] for child in children),
          "dispose reaped both real children after the crash")
    check(native["releases"]["confirmed"] >= 1,
          "at least the crashed generation released on a proven reap")
    check(native["permits"] == 0, "the crash left no settle permit")
    check(native["fds_before"] == native["fds_after"],
          "the crash and dispose leaked no file descriptor")
    stream = evidence["stream"]
    check(stream["entries"] == 0 and stream["terminal"] is False,
          "a crashed non-terminal run commits no text and does not seal")
    check(evidence["cleanup"]["scratch_destroyed"] is True,
          "the crash run destroyed its scratch cluster")
    check(evidence["cleanup"]["proof_ok"] is True,
          "the crash run left a complete cleanup proof")
    return evidence


def _live() -> dict[str, Any]:
    fx.ensure_scratch_postgresql()
    happy = _happy_run()
    crash = _crash_run()
    evidence = happy["evidence"]
    return {
        "happy_run": happy["run_id"],
        "happy": evidence,
        "crash": crash,
    }


def main() -> int:
    _static()
    result = _live()
    happy = result["happy"]
    crash = result["crash"]
    print(f"[passed] v29 g8 joint phase2; cases={CASES}; offline=true; "
          f"native=real_swift; transport=scripted")
    print(f"g8_joint_happy status={happy['run_status']} steps={happy['steps']} "
          f"entries={happy['stream']['entries']} seqs={happy['stream']['global_seq']} "
          f"terminal_seq={happy['stream']['terminal_global_seq']} "
          f"bindings_ready={happy['native']['ready_after_start']} "
          f"effect_bindings={len(happy['native']['effect_bindings'])} "
          f"permits={happy['native']['permits']} "
          f"releases={happy['native']['releases']} "
          f"fds={happy['native']['fds_before']}->{happy['native']['fds_after']} "
          f"projections={happy['model']['projections']} "
          f"control_start_calls={happy['control']['start_calls']} "
          f"control_snapshot_calls={happy['control']['snapshot_calls']}")
    print(f"g8_joint_crash status={crash['run_status']} "
          f"unknown={crash['effects']['unknown']} "
          f"spawn={crash['native']['gateway']['spawn']} "
          f"host_calls={crash['native']['gateway']['host_calls']} "
          f"settle_committed={crash['native']['gateway']['settle_committed']} "
          f"resends={crash['native']['gateway']['resends']} "
          f"releases={crash['native']['releases']}")
    print("not_run: real DeepSeek provider call (controlled parent only); "
          "browser/CDP leg (controlled parent only); production G8-F matrices")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
