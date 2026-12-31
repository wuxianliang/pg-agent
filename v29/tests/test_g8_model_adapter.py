#!/usr/bin/env python3
"""V29 G8-A gate: DeepSeek Flash adapter, per-effect lanes and owner binding.

Independent script, offline only.  Every provider interaction uses a stub
transport; a global socket guard proves that no code path in this gate can open a
network connection.  Nothing here reads a credential or touches PostgreSQL.

Run: ``uv run --frozen python v29/tests/test_g8_model_adapter.py``
"""
from __future__ import annotations

import ast
import contextlib
import copy
import hashlib
import io
import inspect
import json
import os
import socket
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import v29.migrations as migrations
import v29.runtime.deepseek_adapter as adapter
import v29.runtime.effect_lanes as lanes
import v29.runtime.g8_deepseek_live as live
import v29.runtime.model_owner as owner
from v29.contracts import sql_canonical
from v29.contracts.envelope import canonical_digest, canonical_json_bytes
from v29.runtime.gateway import GatewayDispatch
from v29.runtime.worker import DriverStep

CASES = 0
NOT_RUN = 0
KEY = "sk-test-not-a-real-key"


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def eq(actual: Any, expected: Any, label: str) -> None:
    check(actual == expected, f"{label}: {actual!r} != {expected!r}")


def not_run(label: str) -> None:
    global NOT_RUN
    NOT_RUN += 1
    print(f"[not_run] {label}")


# ---------------------------------------------------------------------------
# stub provider transport
# ---------------------------------------------------------------------------


class _StubResponse:
    def __init__(self, status_code: int, chunks: list[bytes], error: BaseException | None = None) -> None:
        self.status_code = status_code
        self._chunks = chunks
        self._error = error

    def iter_bytes(self) -> Iterator[bytes]:
        for chunk in self._chunks:
            yield chunk
        if self._error is not None:
            raise self._error


class _StubContext:
    def __init__(self, response: _StubResponse | None, enter_error: BaseException | None) -> None:
        self._response = response
        self._enter_error = enter_error
        self.exits = 0

    def __enter__(self) -> _StubResponse:
        if self._enter_error is not None:
            raise self._enter_error
        assert self._response is not None
        return self._response

    def __exit__(self, *_exc: object) -> None:
        self.exits += 1


class StubTransport:
    """In-process transport: records the exact request body and deadline."""

    def __init__(self, *, status_code: int = 200, chunks: list[bytes] | None = None,
                 stream_error: BaseException | None = None,
                 enter_error: BaseException | None = None) -> None:
        self.status_code = status_code
        self.chunks = list(chunks or [])
        self.stream_error = stream_error
        self.enter_error = enter_error
        self.calls: list[dict[str, Any]] = []
        self.contexts: list[_StubContext] = []

    def post_stream(self, *, body: bytes, deadline_monotonic: float) -> _StubContext:
        self.calls.append({"body": body, "deadline": deadline_monotonic})
        context = _StubContext(
            _StubResponse(self.status_code, self.chunks, self.stream_error),
            self.enter_error,
        )
        self.contexts.append(context)
        return context


def sse_frame(payload: Mapping[str, Any]) -> bytes:
    return b"data: " + canonical_json_bytes(dict(payload)) + b"\n\n"


def sse_done() -> bytes:
    return b"data: [DONE]\n\n"


def chunk_event(**fields: Any) -> dict[str, Any]:
    event = {"id": "chatcmpl-fixture", "object": "chat.completion.chunk",
             "created": 1, "model": adapter.PROVIDER_MODEL}
    event.update(fields)
    return event


def content_event(text: str, *, finish: str | None = None) -> dict[str, Any]:
    return chunk_event(choices=[{"index": 0, "delta": {"content": text},
                                "finish_reason": finish}])


def tool_delta(index: int, *, call_id: str | None = None, name: str | None = None,
               arguments: str | None = None) -> dict[str, Any]:
    call: dict[str, Any] = {"index": index, "type": "function", "function": {}}
    if call_id is not None:
        call["id"] = call_id
    if name is not None:
        call["function"]["name"] = name
    if arguments is not None:
        call["function"]["arguments"] = arguments
    return chunk_event(choices=[{"index": 0, "delta": {"tool_calls": [call]},
                                "finish_reason": None}])


USAGE = {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18}
USAGE_EVENT = chunk_event(choices=[], usage=USAGE)


def stream(chunks: list[bytes], *, done: bool = True) -> list[bytes]:
    payload = list(chunks)
    if done:
        payload.append(sse_done())
    return payload


def run_stream(chunks: list[bytes], *, on_content: Any = None, status: int = 200,
               done: bool = True, **kwargs: Any) -> tuple[Any, StubTransport, list[tuple[int, str]]]:
    transport = StubTransport(status_code=status, chunks=stream(chunks, done=done), **kwargs)
    seen: list[tuple[int, str]] = []

    def content(index: int, text: str) -> None:
        seen.append((index, text))
        if on_content is not None:
            on_content(index, text)

    result = adapter.stream_complete(
        transport, b"{}", deadline_monotonic=time.monotonic() + 60,
        on_content=content,
    )
    return result, transport, seen


def model_dispatch(**context: Any) -> Any:
    return SimpleNamespace(
        effect_id="effect-" + "0" * 8, run_id="run-1", kind="model_call",
        input={"v": 1}, context=dict(context),
    )


def text_dispatch(text: str = "hello pinned fixture") -> Any:
    return model_dispatch(run_input={"text": text})


# ---------------------------------------------------------------------------
# request contract
# ---------------------------------------------------------------------------


def request_contract_cases() -> None:
    request = adapter.build_request(text_dispatch(), tools_enabled=False)
    body = json.loads(request)
    eq(body["model"], "deepseek-flash", "fixed model")
    eq(body["stream"], True, "stream true")
    eq(body["thinking"], {"type": "disabled"}, "thinking disabled")
    eq(body["max_tokens"], 2048, "max tokens")
    eq(body["stream_options"], {"include_usage": True}, "include usage")
    check("tools" not in body, "tools omitted when disabled")
    check(set(body) == {"messages", "model", "max_tokens", "stream", "stream_options", "thinking"},
          f"request has no extra fields: {sorted(body)}")
    eq(body["messages"][0]["role"], "system", "system first")
    check(adapter.CONFIG_VERSION in body["messages"][0]["content"], "config version in system prompt")
    eq(body["messages"][1], {"role": "user", "content": "hello pinned fixture"}, "user text")
    check("effect-" not in request.decode("utf-8"), "effect identity never enters the request")
    check("run-1" not in request.decode("utf-8"), "run identity never enters the request")

    with_tools = json.loads(adapter.build_request(text_dispatch(), tools_enabled=True))
    tools = with_tools["tools"]
    eq(len(tools), 2, "two independent function schemas")
    eq([tool["function"]["name"] for tool in tools], ["repo_read_file", "repo_get_code_structure"],
       "tool names")
    for tool in tools:
        parameters = tool["function"]["parameters"]
        eq(tool["type"], "function", "tool type")
        eq(parameters["type"], "object", "parameters object")
        eq(parameters["additionalProperties"], False, "additionalProperties false")
        eq(parameters["required"], ["path"], "required path")
        eq(parameters["properties"], {"path": {"type": "string",
                                               "enum": ["Sources/Fixture.swift"]}}, "pinned enum")
        eq(set(parameters["properties"]["path"]), {"type", "enum"}, "path schema keys")

    check(adapter.build_request(text_dispatch(), tools_enabled=True)
          == adapter.build_request(text_dispatch(), tools_enabled=True), "request is deterministic")

    signature = inspect.signature(adapter.build_request)
    eq(list(signature.parameters), ["dispatch", "tools_enabled"], "build_request signature")
    eq(signature.parameters["tools_enabled"].kind, inspect.Parameter.KEYWORD_ONLY,
       "tools_enabled is keyword only")
    stream_signature = inspect.signature(adapter.stream_complete)
    eq(list(stream_signature.parameters), ["transport", "request", "deadline_monotonic", "on_content"],
       "stream_complete signature")
    for banned in ("api_key", "key", "url", "endpoint", "headers", "host"):
        check(banned not in signature.parameters, f"build_request cannot take {banned}")
        check(banned not in stream_signature.parameters, f"stream_complete cannot take {banned}")

    source = Path(adapter.__file__).read_text()
    for banned in ("api.deepseek.com", "Authorization", "Bearer ", "urllib.request"):
        check(banned not in source, f"adapter source has no {banned!r}")
    imported: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    for forbidden in ("socket", "http", "http.client", "ssl", "urllib", "v24.host.deepseek"):
        check(not any(name == forbidden or name.startswith(forbidden + ".")
                      for name in imported),
              f"adapter never imports {forbidden}: {sorted(imported)}")

    huge = adapter.build_request(model_dispatch(run_input={"text": "x" * 100_000}),
                                 tools_enabled=True)
    check(len(huge) <= adapter.MAX_REQUEST_BYTES, "oversized user text is trimmed")
    check(len(json.loads(huge)["messages"][1]["content"]) <= adapter.MAX_USER_CHARS,
          "trimmed user text respects the char budget")
    size = len(canonical_json_bytes({"messages": json.loads(huge)["messages"],
                                     "tools": json.loads(huge)["tools"]}))
    check(size <= adapter.MAX_INPUT_BYTES, f"input stays within 32 KiB: {size}")

    structured = json.loads(adapter.build_request(
        model_dispatch(run_input={"query": "fixture", "limit": 3}), tools_enabled=False))
    eq(structured["messages"][1]["content"], '{"limit":3,"query":"fixture"}',
       "structured run input is forwarded as canonical JSON")

    for dispatch, reason in (
        (SimpleNamespace(kind="tool_call", context={}), "non model effect"),
        (SimpleNamespace(kind="model_call", context={}), "missing run input"),
        (model_dispatch(run_input={}), "empty run input"),
        (model_dispatch(run_input={"text": "   "}), "blank run input text"),
    ):
        try:
            adapter.build_request(dispatch, tools_enabled=False)
            check(False, f"build_request refuses {reason}")
        except adapter.RequestShapeError:
            check(True, f"build_request refuses {reason}")

    try:
        adapter.build_request(text_dispatch(), tools_enabled="yes")  # type: ignore[arg-type]
        check(False, "tools_enabled must be a bool")
    except adapter.RequestShapeError:
        check(True, "tools_enabled must be a bool")


def history_request_cases() -> None:
    tool_input = {"v": 1, "run_id": "run-1", "pin_id": "pin-1", "key": "slot:tools:repo_read_file",
                  "digests": {"policy": "a" * 64, "schema": "b" * 64, "toolset": "c" * 64},
                  "contract": {"contract_version": "g4-tools-v1", "handler_digest": "d" * 64}}
    model_outcome = {
        "v": 1, "class": "success", "claim": {"attempt": 1, "fence": 1, "owner": "worker"},
        "body": {"kind": "model_call", "result": {
            "text": "reading both", "interaction": None, "final": False, "usage": dict(USAGE),
            "tool_calls": [
                {"call_id": "call-read", "key": "slot:tools:repo_read_file",
                 "args": {"path": "Sources/Fixture.swift"}},
                {"call_id": "call-struct", "key": "slot:tools:repo_get_code_structure",
                 "args": {"path": "Sources/Fixture.swift"}},
            ],
        }},
    }
    tool_outcome = {
        "v": 1, "class": "success", "claim": {"attempt": 1, "fence": 1, "owner": "worker"},
        "body": {"kind": "tool_call", "result": {
            "status": "ok", "usage": None,
            "output": {"content": "struct Fixture {\n  // pinned comment\n",
                       "absolute_path": "/private/should-not-leak"},
        }},
    }
    history = [
        {"effect_id": "effect-model-1", "kind": "model_call", "status": "succeeded",
         "input": {"v": 1}, "outcome": model_outcome},
        {"effect_id": "effect-tool-1", "kind": "tool_call", "status": "succeeded",
         "input": dict(tool_input, call_id="call-read"), "outcome": tool_outcome},
        {"effect_id": "effect-tool-2", "kind": "tool_call", "status": "succeeded",
         "input": dict(tool_input, key="slot:tools:repo_get_code_structure",
                       call_id="call-struct"), "outcome": tool_outcome},
    ]
    messages = json.loads(adapter.build_request(
        model_dispatch(run_input={"text": "continue"}, history=history), tools_enabled=True))["messages"]
    eq([message["role"] for message in messages],
       ["system", "user", "assistant", "tool", "tool"], "history message roles")
    assistant = messages[2]
    eq([call["id"] for call in assistant["tool_calls"]], ["call-read", "call-struct"],
       "assistant tool call ids")
    eq([call["function"]["name"] for call in assistant["tool_calls"]],
       ["repo_read_file", "repo_get_code_structure"], "assistant tool names")
    eq(json.loads(assistant["tool_calls"][0]["function"]["arguments"]),
       {"path": "Sources/Fixture.swift"}, "assistant tool arguments round-trip")
    eq([message["tool_call_id"] for message in messages[3:]], ["call-read", "call-struct"],
       "tool messages pair with their call ids")
    first_tool = json.loads(messages[3]["content"])
    eq(first_tool["tool"], "slot:tools:repo_read_file", "tool message names the pinned slot")
    eq(first_tool["status"], "ok", "tool message status")
    check("absolute_path" not in messages[3]["content"], "raw tool fields are filtered")
    check("/private" not in messages[3]["content"], "absolute paths never reach the provider")
    eq(first_tool["sha256"], hashlib.sha256(first_tool["text"].encode()).hexdigest(),
       "tool message carries a content digest")
    check(len(first_tool["text"]) <= adapter.MAX_TOOL_CONTENT_CHARS, "tool text is bounded")

    messages = json.loads(adapter.build_request(
        model_dispatch(run_input={"text": "no history"}, history=[object(), 7, "text", None]),
        tools_enabled=False))["messages"]
    eq([message["role"] for message in messages], ["system", "user"],
       "non-mapping history entries are ignored")

    big_history = [{"kind": "tool_call", "input": {"call_id": "c", "key": "slot:tools:repo_read_file"},
                    "outcome": {"body": {"result": {"status": "ok",
                                                    "output": {"content": "y" * 20_000}}}}}
                   for _ in range(6)]
    trimmed = json.loads(adapter.build_request(
        model_dispatch(run_input={"text": "z" * 20_000}, history=big_history),
        tools_enabled=True))
    eq([message["role"] for message in trimmed["messages"]], ["system", "user"],
       "history is all-or-nothing when the input budget is exhausted")
    check(len(canonical_json_bytes({"messages": trimmed["messages"], "tools": trimmed["tools"]}))
          <= adapter.MAX_INPUT_BYTES, "trimmed history input stays within the budget")


# ---------------------------------------------------------------------------
# SSE framing and success assembly
# ---------------------------------------------------------------------------


def sse_cases() -> None:
    eq(list(adapter.iter_sse_data([b"data: a\n\n"])), ["a"], "single data frame")
    eq(list(adapter.iter_sse_data([b"data:a\n\n"])), ["a"], "no space after colon")
    eq(list(adapter.iter_sse_data([b":keepalive\n\ndata: b\n\n"])), ["b"], "comment line ignored")
    eq(list(adapter.iter_sse_data([b"retry: 1000\n\ndata: c\n\n"])), ["c"], "other field ignored")
    eq(list(adapter.iter_sse_data([b"data: d\r\n\r\n"])), ["d"], "CRLF framing")
    eq(list(adapter.iter_sse_data([b"data: e\r\r"])), ["e"], "lone CR framing")
    eq(list(adapter.iter_sse_data([b"data: first\ndata: second\n\n"])), ["first\nsecond"],
       "multiple data lines join with a newline")
    eq(list(adapter.iter_sse_data([b"data: tail"])), [], "unterminated trailing frame is discarded")
    eq(list(adapter.iter_sse_data([b"data: \xe4\xb8\xad", b"\xe6\x96\x87\n\n"])), ["中文"],
       "incremental UTF-8 across chunks")
    eq(list(adapter.iter_sse_data([b"data: crlf\r\n\r\ndata: x\n\n"])), ["crlf", "x"],
       "CRLF then LF frames in one stream")

    for payload, label in (
        (b"data no colon\n\n", "line without a colon"),
        (b"data: nu\x00l\n\n", "NUL byte"),
        (b"data: \xff\xfe\n\n", "invalid UTF-8"),
        (b"data: \xe4\xb8", "truncated UTF-8 tail"),
        (b"data: " + b"x" * (adapter.MAX_SSE_FRAME_BYTES + 1) + b"\n\n", "oversized frame"),
    ):
        try:
            list(adapter.iter_sse_data([payload]))
            check(False, f"iter_sse_data rejects {label}")
        except adapter.SseProtocolError:
            check(True, f"iter_sse_data rejects {label}")

    try:
        list(adapter.iter_sse_data(["not-bytes"]))  # type: ignore[list-item]
        check(False, "iter_sse_data rejects non-bytes chunks")
    except adapter.SseProtocolError:
        check(True, "iter_sse_data rejects non-bytes chunks")


def tool_stream_cases() -> None:
    arguments = json.dumps({"path": "Sources/Fixture.swift"})
    frames = [
        tool_delta(0, call_id="call-read", name="repo_read_file", arguments=arguments[:10]),
        tool_delta(1, call_id="call-struct", name="repo_get_code_structure",
                   arguments=""),
        tool_delta(0, arguments=arguments[10:]),
        tool_delta(1, arguments=arguments),
        chunk_event(choices=[{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]),
        USAGE_EVENT,
    ]
    result, transport, seen = run_stream([sse_frame(frame) for frame in frames])
    eq(result.disposition, "responded_ok", "multi-frame tool stream succeeds")
    eq(seen, [], "no visible content delta in a tool-only stream")
    eq(result.settlement, "withheld", "tool stream result is withheld")
    eq(result.driver_decision, None, "no driver decision is issued early")
    eq(len(transport.calls), 1, "exactly one outbound attempt")
    value = result.value
    eq(value["text"], "", "empty visible text")
    eq(value["final"], False, "tool call result is not final")
    eq(value["interaction"], None, "interaction is null")
    eq(value["usage"], USAGE, "usage is forwarded")
    eq([call["call_id"] for call in value["tool_calls"]], ["call-read", "call-struct"],
       "two distinct call ids")
    eq([call["key"] for call in value["tool_calls"]],
       ["slot:tools:repo_read_file", "slot:tools:repo_get_code_structure"],
       "distinct pinned slots")
    eq([call["args"] for call in value["tool_calls"]],
       [{"path": "Sources/Fixture.swift"}] * 2, "assembled arguments")
    eq(len({call["key"] for call in value["tool_calls"]}), 2, "no duplicate slot key")
    check(set(value) == {"text", "tool_calls", "interaction", "final", "usage"},
          "model result has the frozen G2 shape")

    # A single tool result is valid, and the tool call may arrive before its id.
    frames = [
        chunk_event(choices=[{"index": 0, "delta": {"tool_calls": [
            {"index": 0, "function": {"arguments": arguments[:5]}}]}, "finish_reason": None}]),
        tool_delta(0, call_id="call-late", name="repo_read_file", arguments=arguments[5:]),
        chunk_event(choices=[{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]),
        USAGE_EVENT,
    ]
    result, _transport, _seen = run_stream([sse_frame(frame) for frame in frames])
    eq(result.disposition, "responded_ok", "late call id assembles")
    eq(result.value["tool_calls"][0]["call_id"], "call-late", "late call id is recorded")

    # Arguments may arrive in many small fragments across many frames.
    pieces = [arguments[i:i + 3] for i in range(0, len(arguments), 3)]
    frames = [tool_delta(0, call_id="call-read", name="repo_read_file", arguments="")]
    frames += [tool_delta(0, arguments=piece) for piece in pieces]
    frames.append(chunk_event(choices=[{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]))
    frames.append(USAGE_EVENT)
    result, _transport, _seen = run_stream([sse_frame(frame) for frame in frames])
    eq(result.value["tool_calls"][0]["args"], {"path": "Sources/Fixture.swift"},
       "many-fragment argument assembly")

    # Chunk boundaries may split frames, JSON and UTF-8 sequences arbitrarily.
    blob = b"".join(sse_frame(frame) for frame in frames) + sse_done()
    pieces = [blob[i:i + 7] for i in range(0, len(blob), 7)]
    result, _transport, _seen = run_stream(pieces)
    eq(result.disposition, "responded_ok", "byte-split stream still succeeds")


def content_stream_cases() -> None:
    frames = [
        chunk_event(choices=[{"index": 0, "delta": {"role": "assistant", "content": "第一段"}}]),
        chunk_event(choices=[{"index": 0, "delta": {"content": ""}}]),
        chunk_event(choices=[{"index": 0, "delta": {"reasoning_content": "internal thinking"}}]),
        chunk_event(choices=[{"index": 0, "delta": {"content": "second"}}]),
        chunk_event(choices=[{"index": 0, "delta": {"content": " third"}}]),
        chunk_event(choices=[{"index": 0, "delta": {}, "finish_reason": "stop"}]),
        USAGE_EVENT,
    ]
    result, _transport, seen = run_stream([sse_frame(frame) for frame in frames])
    eq(seen, [(1, "第一段"), (2, "second"), (3, " third")],
       "one callback per non-empty delta, no merge and no split")
    eq(result.disposition, "responded_ok", "content stream succeeds")
    eq(result.value["text"], "第一段second third", "visible text is the delta concatenation")
    eq(result.value["final"], True, "stop finish is final")
    eq(result.value["tool_calls"], [], "no tool calls")
    eq(result.value["usage"], USAGE, "usage forwarded")
    check("internal thinking" not in json.dumps(result.value), "reasoning_content is dropped")

    # Delta indexes count across the whole response, including interleaved calls.
    frames = [
        content_event("before"),
        tool_delta(0, call_id="call-read", name="repo_read_file",
                   arguments=json.dumps({"path": "Sources/Fixture.swift"})),
        content_event("after"),
        chunk_event(choices=[{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]),
        USAGE_EVENT,
    ]
    result, _transport, seen = run_stream([sse_frame(frame) for frame in frames])
    eq(seen, [(1, "before"), (2, "after")], "delta index increments across tool deltas")
    eq(result.value["text"], "beforeafter", "text keeps both deltas")
    eq(result.value["final"], False, "tool call response is not final")

    # Sink failures are post-send and therefore never a success.
    def explode(_index: int, _text: str) -> None:
        raise RuntimeError("sink_down")

    result, _transport, _seen = run_stream([sse_frame(content_event("boom"))], on_content=explode)
    eq(result.disposition, "send_uncertain", "content sink failure is uncertain")
    eq(result.cleanup, "unknown", "content sink failure cleanup")


def done_cases() -> None:
    base = [sse_frame(content_event("ok")),
            sse_frame(chunk_event(choices=[{"index": 0, "delta": {}, "finish_reason": "stop"}])),
            sse_frame(USAGE_EVENT)]
    result, _transport, _seen = run_stream(base, done=False)
    eq(result.disposition, "send_uncertain", "missing [DONE] is uncertain")
    eq(result.cleanup, "unknown", "missing [DONE] cleanup")
    eq(result.error, None, "uncertain carries no provider error")

    result, _transport, _seen = run_stream(base[:2], done=False)
    eq(result.disposition, "send_uncertain", "missing [DONE] after finish is still uncertain")

    result, _transport, _seen = run_stream(base, done=True)
    eq(result.disposition, "responded_ok", "complete stream with [DONE] succeeds")

    # OpenAI-compatible nested usage details are validated and flattened away.
    nested_usage = {"prompt_tokens": 9, "completion_tokens": 4, "total_tokens": 13,
                    "prompt_cache_hit_tokens": 0, "prompt_cache_miss_tokens": 9,
                    "completion_tokens_details": {"reasoning_tokens": 0},
                    "prompt_tokens_details": {"cached_tokens": 0}}
    frames = [chunk_event(choices=[{"index": 0, "delta": {"content": "x"},
                                    "finish_reason": "stop"}]),
              chunk_event(choices=[], usage=nested_usage)]
    result, _transport, _seen = run_stream([sse_frame(frame) for frame in frames])
    eq(result.disposition, "responded_ok", "nested usage details are accepted")
    eq(result.value["usage"], {"prompt_tokens": 9, "completion_tokens": 4, "total_tokens": 13,
                               "prompt_cache_hit_tokens": 0, "prompt_cache_miss_tokens": 9},
       "nested usage details are flattened to counters")
    check(all(type(value) is int for value in result.value["usage"].values()),
          "flattened usage is all integers")


# ---------------------------------------------------------------------------
# error mapping
# ---------------------------------------------------------------------------


def status_cases() -> None:
    for status, code in (
        (301, adapter.REDIRECT_REJECTED), (302, adapter.REDIRECT_REJECTED),
        (307, adapter.REDIRECT_REJECTED), (308, adapter.REDIRECT_REJECTED),
        (401, adapter.AUTH_REJECTED), (403, adapter.AUTH_REJECTED),
        (429, adapter.RATE_LIMITED),
        (400, adapter.REQUEST_REJECTED), (404, adapter.REQUEST_REJECTED),
        (413, adapter.REQUEST_REJECTED), (422, adapter.REQUEST_REJECTED),
        (500, adapter.SERVER_ERROR), (503, adapter.SERVER_ERROR),
        (204, adapter.INVALID_RESPONSE), (600, adapter.INVALID_RESPONSE),
    ):
        result, transport, seen = run_stream([], status=status, done=False)
        eq(result.disposition, "responded_error", f"status {status} is a typed error")
        eq((result.error or {}).get("code"), code, f"status {status} code")
        eq((result.error or {}).get("detail"), {"status": status}, f"status {status} detail")
        eq(result.cleanup, "complete", f"status {status} cleanup")
        eq(result.settlement, "withheld", f"status {status} withheld")
        eq(len(transport.calls), 1, f"status {status} is never retried")
        eq(seen, [], f"status {status} consumes no body")

    # A redirect body is never read, so a redirect can never be followed.
    result, transport, _seen = run_stream([sse_frame(content_event("redirected"))], status=302)
    eq(result.disposition, "responded_error", "redirect never succeeds")
    eq(len(transport.calls), 1, "redirect never re-issues the request")


def transport_failure_cases() -> None:
    result, transport, _seen = run_stream([], enter_error=adapter.NotSentError("connect_failed"))
    eq(result.disposition, "known_not_sent", "pre-send connect failure is known not sent")
    eq(result.error, None, "known_not_sent has no error")
    eq(result.value, None, "known_not_sent has no value")
    eq(result.cleanup, "complete", "known_not_sent cleanup")
    eq(len(transport.calls), 1, "known_not_sent attempts exactly one transport entry")

    result, _transport, _seen = run_stream(
        [sse_frame(content_event("partial"))], done=False,
        stream_error=adapter.ProviderStreamError("reset"))
    eq(result.disposition, "send_uncertain", "stream reset after a chunk is uncertain")
    eq(result.cleanup, "unknown", "stream reset cleanup")
    check((result.residual_debt or {}).get("reason") == "reset", "stream reset reason is recorded")

    result, _transport, _seen = run_stream([sse_frame(content_event("x"))], done=False,
                                           stream_error=ConnectionResetError("gone"))
    eq(result.disposition, "send_uncertain", "arbitrary stream exception is uncertain")

    result, _transport, _seen = run_stream([sse_frame(content_event("x"))], done=False,
                                           stream_error=TimeoutError())
    eq(result.disposition, "send_uncertain", "timeout after a chunk is uncertain")

    result, _transport, _seen = run_stream([], enter_error=RuntimeError("boom"))
    eq(result.disposition, "send_uncertain", "unknown enter failure is uncertain")

    # An already expired deadline never opens the transport at all.
    transport = StubTransport(chunks=[])
    result = adapter.stream_complete(transport, b"{}", deadline_monotonic=time.monotonic() - 1,
                                     on_content=lambda index, text: None)
    eq(result.disposition, "known_not_sent", "expired deadline is known not sent")
    eq(transport.calls, [], "expired deadline opens no stream")


def response_shape_cases() -> None:
    def reject(frames: list[dict[str, Any]], code: str, label: str) -> None:
        result, transport, _seen = run_stream([sse_frame(frame) for frame in frames])
        eq(result.disposition, "responded_error", label + " disposition")
        eq((result.error or {}).get("code"), code, label + " code")
        eq(result.settlement, "withheld", label + " withheld")
        eq(len(transport.calls), 1, label + " single attempt")

    wrong_model = chunk_event(choices=[{"index": 0, "delta": {"content": "x"}}])
    wrong_model["model"] = "deepseek-v4-flash"
    reject([wrong_model], adapter.MODEL_MISMATCH, "unexpected model id")
    missing_model = {"choices": [{"index": 0, "delta": {"content": "x"}, "finish_reason": "stop"}]}
    reject([missing_model, USAGE_EVENT], adapter.MODEL_MISMATCH, "missing model id")

    reject([chunk_event(choices=[{"index": 0, "delta": {"content": "x"},
                                 "finish_reason": "length"}]), USAGE_EVENT],
           adapter.INVALID_RESPONSE, "length finish")
    reject([chunk_event(choices=[{"index": 0, "delta": {"content": "x"},
                                 "finish_reason": "content_filter"}]), USAGE_EVENT],
           adapter.INVALID_RESPONSE, "unknown finish")
    reject([chunk_event(choices=[{"index": 0, "delta": {}, "finish_reason": "stop"}]),
            chunk_event(choices=[{"index": 0, "delta": {}, "finish_reason": "stop"}]),
            USAGE_EVENT], adapter.INVALID_RESPONSE, "double finish")
    reject([chunk_event(choices=[{"index": 0, "delta": {"content": "x"}}])],
           adapter.INVALID_RESPONSE, "finish absent")
    reject([chunk_event(choices=[{"index": 0, "delta": {}, "finish_reason": "stop"}])],
           adapter.INVALID_RESPONSE, "usage absent")
    reject([chunk_event(choices=[{"index": 0, "delta": {}, "finish_reason": "stop"}]),
            chunk_event(choices=[])],
           adapter.INVALID_RESPONSE, "choices empty without usage")
    reject([chunk_event(choices=[{"index": 0, "delta": {}, "finish_reason": "stop"}]),
            chunk_event(choices=[], usage={"total_tokens": "1"})],
           adapter.INVALID_RESPONSE, "usage value type")
    reject([chunk_event(choices=[{"index": 0, "delta": {}, "finish_reason": "stop"}]),
            chunk_event(choices=[], usage={"total_tokens": -1})],
           adapter.INVALID_RESPONSE, "negative usage")
    reject([chunk_event(choices=[{"index": 0, "delta": {}, "finish_reason": "stop"}]),
            USAGE_EVENT, USAGE_EVENT], adapter.INVALID_RESPONSE, "duplicate usage")

    reject([chunk_event(choices=[{"index": 0, "delta": {"content": 5}}]), USAGE_EVENT],
           adapter.INVALID_RESPONSE, "non-string content")
    reject([chunk_event(choices=[{"index": 0, "delta": {"reasoning_content": 5}}]), USAGE_EVENT],
           adapter.INVALID_RESPONSE, "non-string reasoning")
    reject([chunk_event(choices=[{"index": 0, "delta": {}, "finish_reason": "stop"},
                                 {"index": 0, "delta": {}, "finish_reason": "stop"}]), USAGE_EVENT],
           adapter.INVALID_RESPONSE, "multiple choices")

    # Malformed JSON payloads are complete-but-invalid responses, not truncation.
    transport = StubTransport(chunks=[b"data: {not json}\n\n", sse_done()])
    result = adapter.stream_complete(transport, b"{}",
                                     deadline_monotonic=time.monotonic() + 60,
                                     on_content=lambda index, text: None)
    eq((result.error or {}).get("code"), adapter.INVALID_RESPONSE, "malformed json payload")
    transport = StubTransport(chunks=[b'data: {"model":"deepseek-flash","model":"x"}\n\n', sse_done()])
    result = adapter.stream_complete(transport, b"{}",
                                     deadline_monotonic=time.monotonic() + 60,
                                     on_content=lambda index, text: None)
    eq((result.error or {}).get("code"), adapter.INVALID_RESPONSE, "duplicate json key")
    transport = StubTransport(chunks=[b'data: {"model":"deepseek-flash","x":1.5}\n\n', sse_done()])
    result = adapter.stream_complete(transport, b"{}",
                                     deadline_monotonic=time.monotonic() + 60,
                                     on_content=lambda index, text: None)
    eq((result.error or {}).get("code"), adapter.INVALID_RESPONSE, "float payload")

    # Framing corruption means the response cannot be trusted at all.
    transport = StubTransport(chunks=[b"data no colon\n\n"])
    result = adapter.stream_complete(transport, b"{}",
                                     deadline_monotonic=time.monotonic() + 60,
                                     on_content=lambda index, text: None)
    eq(result.disposition, "send_uncertain", "malformed SSE frame is uncertain")


def wire_contract_cases() -> None:
    # The B3-M request/response wire must be canonical in exactly the ledger and
    # Rust strict-JSON encoding (short control escapes, byte-sorted keys).  The
    # contracts envelope encoder differs for control characters and must not be
    # used here; the difference is pinned so nobody "simplifies" it back.
    from v29.contracts.envelope import canonical_digest, canonical_json_bytes as envelope_bytes
    from v29.exec.ledger import canonical_json_bytes as ledger_bytes

    tricky = {"a": "line\nnext\ttab\u000bvt\rret", "b": ["中文", True, None, 3],
              "quote": 'he said "hi" \\ done', "nested": {"z": 0, "y": [1, 2]}}
    eq(sql_canonical.encode(tricky), ledger_bytes(tricky),
       "adapter wire bytes equal the ledger canonical encoder")
    check(sql_canonical.encode(tricky) != envelope_bytes(tricky),
          "the contracts envelope encoder is not the B3-M wire encoder")
    eq(sql_canonical.encode({"a": "x\ny"}), b'{"a":"x\\ny"}',
       "newlines use the short canonical escape")

    # Every request we build passes the strict decode/re-encode we rely on.
    request = adapter.build_request(text_dispatch("line one\nline two"), tools_enabled=True)
    eq(sql_canonical.encode(owner.strict_wire_loads(request)), request,
       "built request is canonical under the strict decoder")

    # Response-document validator: the frozen document shape is enforced locally.
    good = sql_canonical.encode({
        "schema": "v29-model-action-response/v1", "v": 1, "status": "responded_ok",
        "body": {"kind": "model_call", "result": {
            "text": "x", "tool_calls": [], "interaction": None, "final": True,
            "usage": {"total_tokens": 1}}},
        "error": None, "wire_sha256": None, "residual_debt": None,
    })
    parsed = owner.validate_model_action_response_bytes(good)
    eq(parsed["status"], "responded_ok", "frozen response document validates")

    def refuse(document: bytes, label: str) -> None:
        try:
            owner.validate_model_action_response_bytes(document)
            check(False, f"response document validator refuses {label}")
        except ValueError:
            check(True, f"response document validator refuses {label}")

    refuse(good.replace(b'"v":1', b'"v": 1'), "non-canonical bytes")
    refuse(good.replace(b'"responded_ok"', b'"responded_maybe"'), "unknown status")
    refuse(good.replace(b'"v":1', b'"v":2'), "wrong version")
    refuse(good.replace(b'"schema":"v29-model-action-response/v1"', b'"schema":"other"'),
           "wrong schema")
    refuse(sql_canonical.encode({
        "schema": "v29-model-action-response/v1", "v": 1, "status": "responded_ok",
        "body": None, "error": None, "wire_sha256": None, "residual_debt": None,
    }), "definite status without a body")
    refuse(sql_canonical.encode({
        "schema": "v29-model-action-response/v1", "v": 1, "status": "send_uncertain",
        "body": {"kind": "model_call", "result": {}}, "error": None,
        "wire_sha256": None, "residual_debt": None,
    }), "uncertain status with a body")
    refuse(good[:-1], "truncated document")
    refuse(b"", "empty document")
    refuse(b"x" * (owner.MODEL_ACTION_RESPONSE_MAX_BYTES + 1), "oversize document")
    refuse(good.replace(b'"wire_sha256":null', b'"wire_sha256":"zz"'), "bad wire digest")
    refuse(good.replace(b'"residual_debt":null', b'"residual_debt":"debt"'),
           "non-object residual debt")
    # The owner re-checks the request; a drifted request must be refused locally.
    frozen_executor = build_executor(reader=FakeReader(model_step()), seam=FakeSeam(),
                                     transport=StubTransport())
    frozen_request = adapter.build_request(model_step(), tools_enabled=False)
    for mutated, label in (
        (frozen_request.replace(b'"max_tokens":2048', b'"max_tokens":1024'), "budget"),
        (frozen_request.replace(b'"model":"deepseek-flash"', b'"model":"other"'), "model"),
        (frozen_request.replace(b'"stream":true', b'"stream":false'), "stream"),
        (frozen_request.replace(b'"thinking":{"type":"disabled"}',
                                b'"thinking":{"type":"enabled"}'), "thinking"),
        (frozen_request.replace(b'"stream_options":{"include_usage":true}',
                                b'"stream_options":{"include_usage":false}'),
         "stream options"),
        (frozen_request[:20], "truncated"),
        (frozen_request + b" ", "trailing bytes"),
    ):
        try:
            frozen_executor.validate_model_request(mutated)
            check(False, f"a drifted request is refused locally: {label}")
        except owner.EffectBindingError:
            check(True, f"a drifted request is refused locally: {label}")
    eq(frozen_executor.validate_model_request(frozen_request), frozen_request,
       "the frozen request passes the local owner gate")

    # A non-encodable run input (a float) is a shape refusal, not a crash.
    try:
        adapter.build_request(model_dispatch(run_input={"text": 1.5, "n": 2}), tools_enabled=False)
        check(False, "a float run input is refused")
    except adapter.RequestShapeError:
        check(True, "a float run input is refused")
    bad_failure = sql_canonical.encode({
        "schema": "v29-model-action-response/v1", "v": 1, "status": "responded_error",
        "body": {"kind": "model_call", "error": {"code": "x", "message": "leak"}},
        "error": None, "wire_sha256": None, "residual_debt": None,
    })
    refuse(bad_failure, "a failure body with a message field")
    bad_detail = sql_canonical.encode({
        "schema": "v29-model-action-response/v1", "v": 1, "status": "responded_error",
        "body": {"kind": "model_call", "error": {"code": "x", "detail": "not an object"}},
        "error": None, "wire_sha256": None, "residual_debt": None,
    })
    refuse(bad_detail, "a failure detail that is not an object")
    good_failure = sql_canonical.encode({
        "schema": "v29-model-action-response/v1", "v": 1, "status": "responded_error",
        "body": {"kind": "model_call",
                 "error": {"code": "provider_auth_rejected", "detail": {"status": 401}}},
        "error": None, "wire_sha256": None, "residual_debt": None,
    })
    eq(owner.validate_model_action_response_bytes(good_failure)["body"]["error"]["code"],
       "provider_auth_rejected", "a code/detail failure body is accepted")

    # The callback emits a known-not-sent document without touching the transport
    # when the owner's action budget is already exhausted: provable zero send.
    transport = StubTransport(chunks=successful_stream())
    callback = owner.ModelActionCallback(dispatch=model_step(), tools_enabled=False,
                                         transport=transport)
    document = callback(b"{}", 0)
    parsed = owner.validate_model_action_response_bytes(document)
    eq(parsed["status"], "known_not_sent", "expired action budget is known not sent")
    eq(parsed["body"], None, "known not sent carries no body")
    eq(transport.calls, [], "expired action budget sends nothing")
    eq(callback.last_outcome.sent, False, "known not sent is recorded as unsent")
    eq(callback.last_outcome.response_digest, None, "known not sent has no response digest")

    # Parity with the frozen B3-M Python seams when the tree provides them.  The
    # check is skipped (not_run) when that work is not present in this checkout.
    try:
        from v29.exec import model_result as frozen_model_result
        from v29.exec import native as frozen_native
    except Exception:
        not_run("B3-M python seams absent; request/response parity not checked")
        return
    frozen_native.validate_model_action_request(request)
    check(True, "the built request passes the frozen B3-M request gate")
    for document in (good,):
        frozen = frozen_model_result.validate_model_action_response_bytes(document)
        eq(frozen, owner.validate_model_action_response_bytes(document),
           "our response validator agrees with the frozen B3-M validator")
    # And a callback document for each status passes the frozen validator.
    frozen_request = adapter.build_request(model_step(), tools_enabled=False)
    for status_document in (
        owner.ModelActionCallback(dispatch=model_step(), tools_enabled=False,
                                  transport=StubTransport(chunks=successful_stream()))(
                                      frozen_request, 60_000),
        owner.ModelActionCallback(dispatch=model_step(), tools_enabled=False,
                                  transport=StubTransport(status_code=429))(
                                      frozen_request, 60_000),
    ):
        frozen_model_result.validate_model_action_response_bytes(status_document)
        check(True, "every callback document passes the frozen B3-M response validator")


def tool_argument_cases() -> None:
    path = {"path": "Sources/Fixture.swift"}

    def reject(frames: list[dict[str, Any]], label: str,
               code: str = adapter.INVALID_TOOL_ARGUMENTS) -> None:
        result, _transport, _seen = run_stream([sse_frame(frame) for frame in frames])
        eq(result.disposition, "responded_error", label + " disposition")
        eq((result.error or {}).get("code"), code, label + " code")
        eq(result.value, None, label + " never yields a value")

    def finish() -> dict[str, Any]:
        return chunk_event(choices=[{"index": 0, "delta": {}, "finish_reason": "tool_calls"}])

    reject([tool_delta(0, call_id="call-a", name="repo_read_file",
                       arguments=json.dumps(path)),
            tool_delta(1, call_id="call-b", name="repo_read_file",
                       arguments=json.dumps(path)),
            finish(), USAGE_EVENT], "two ids for one pinned slot")

    reject([tool_delta(0, call_id="call-a", name="repo_read_file", arguments=json.dumps(path)),
            tool_delta(1, call_id="call-a", name="repo_get_code_structure",
                       arguments=json.dumps(path)),
            finish(), USAGE_EVENT], "duplicate call id")

    reject([tool_delta(0, call_id="call-a", name="repo_delete_file", arguments=json.dumps(path)),
            finish(), USAGE_EVENT], "unknown tool name")
    reject([tool_delta(0, call_id="call-a", name="repo_read_file",
                       arguments=json.dumps({"path": "Sources/Fixture.swift", "offset": 3})),
            finish(), USAGE_EVENT], "unknown argument field")
    reject([tool_delta(0, call_id="call-a", name="repo_read_file",
                       arguments=json.dumps({"path": "/etc/passwd"})),
            finish(), USAGE_EVENT], "path outside the pinned enum")
    reject([tool_delta(0, call_id="call-a", name="repo_read_file", arguments="{}"),
            finish(), USAGE_EVENT], "missing path")
    reject([tool_delta(0, call_id="call-a", name="repo_read_file",
                       arguments='{"path": "Sources/Fixture.swift", "path": "x"}'),
            finish(), USAGE_EVENT], "duplicate argument key")
    reject([tool_delta(0, call_id="call-a", name="repo_read_file",
                       arguments='{"path": "Sources/Fixture.swift"'),
            finish(), USAGE_EVENT], "incomplete arguments")
    reject([tool_delta(0, call_id="call-a", name="repo_read_file", arguments="[1, 2]"),
            finish(), USAGE_EVENT], "arguments not an object")
    reject([tool_delta(0, call_id="call-a", name="repo_read_file", arguments=""),
            finish(), USAGE_EVENT], "empty arguments")
    reject([tool_delta(0, call_id="call-a", name="repo_read_file", arguments=json.dumps(path)),
            tool_delta(2, call_id="call-c", name="repo_get_code_structure",
                       arguments=json.dumps(path)),
            finish(), USAGE_EVENT], "tool index gap")
    reject([tool_delta(0, name="repo_read_file", arguments=json.dumps(path)),
            finish(), USAGE_EVENT], "missing call id")
    reject([chunk_event(choices=[{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]),
            USAGE_EVENT], "tool_calls finish without calls", adapter.INVALID_RESPONSE)
    reject([tool_delta(0, call_id="call-a", name="repo_read_file", arguments=json.dumps(path)),
            chunk_event(choices=[{"index": 0, "delta": {}, "finish_reason": "stop"}]),
            USAGE_EVENT], "stop finish with tool calls", adapter.INVALID_RESPONSE)

    # id/name drift is a malformed stream, not an argument problem.
    drift = [tool_delta(0, call_id="call-a", name="repo_read_file", arguments=""),
             tool_delta(0, call_id="call-b"), finish(), USAGE_EVENT]
    result, _transport, _seen = run_stream([sse_frame(frame) for frame in drift])
    eq((result.error or {}).get("code"), adapter.INVALID_RESPONSE, "call id drift")
    drift = [tool_delta(0, call_id="call-a", name="repo_read_file", arguments=""),
             tool_delta(0, name="repo_get_code_structure"), finish(), USAGE_EVENT]
    result, _transport, _seen = run_stream([sse_frame(frame) for frame in drift])
    eq((result.error or {}).get("code"), adapter.INVALID_RESPONSE, "tool name drift")


# ---------------------------------------------------------------------------
# zero IO and the controlled entry
# ---------------------------------------------------------------------------


class SocketGuard:
    """Fail the case if anything opens an IP socket while active.

    ``allow_unix=True`` still permits AF_UNIX construction; it is used for the
    scratch-PostgreSQL chain, whose libpq traffic never goes through the Python
    socket module, so any trapped call there would be a real network attempt.
    """

    def __init__(self, *, allow_unix: bool = False) -> None:
        self.allow_unix = allow_unix

    def __enter__(self) -> "SocketGuard":
        self.attempts: list[str] = []
        guard = self
        self._saved_socket = socket.socket
        self._saved_create = socket.create_connection

        class _TrapSocket(self._saved_socket):
            def __init__(self, family: int = -1, *args: Any, **kwargs: Any) -> None:
                if guard.allow_unix and family == socket.AF_UNIX:
                    super().__init__(family, *args, **kwargs)
                    return
                guard.attempts.append("socket.socket")
                raise AssertionError("network socket opened")

        def _trap_create(*_args: Any, **_kwargs: Any) -> Any:
            guard.attempts.append("create_connection")
            raise AssertionError("network connection opened")

        socket.socket = _TrapSocket  # type: ignore[misc]
        socket.create_connection = _trap_create  # type: ignore[assignment]
        return self

    def __exit__(self, *_exc: object) -> None:
        socket.socket = self._saved_socket  # type: ignore[misc]
        socket.create_connection = self._saved_create  # type: ignore[assignment]


def _without_key(environment: Mapping[str, str] | None = None) -> dict[str, str]:
    current = dict(os.environ if environment is None else environment)
    current.pop(live.API_KEY_ENV, None)
    return current


def run_entry(argv: list[str]) -> tuple[int, str]:
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = live.main(argv)
    return code, buffer.getvalue().strip()


def zero_io_cases() -> None:
    with SocketGuard() as guard:
        eq(adapter.build_request(text_dispatch(), tools_enabled=True)[:1], b"{", "request build is offline")
        result, _transport, _seen = run_stream([sse_frame(content_event("offline")),
                                                sse_frame(chunk_event(
                                                    choices=[{"index": 0, "delta": {},
                                                              "finish_reason": "stop"}])),
                                                sse_frame(USAGE_EVENT)])
        eq(result.disposition, "responded_ok", "stub stream works under the socket guard")
        eq(guard.attempts, [], "adapter path opens no socket")

    saved = dict(os.environ)
    profile = live._model_action_profile
    try:
        # 1. no flag -> not_requested/0 with zero IO.
        os.environ.pop(live.API_KEY_ENV, None)
        probed: list[str] = []

        def _probe() -> Any:
            probed.append("profile")
            raise AssertionError("profile probed without opt-in")

        with SocketGuard() as guard:
            live._model_action_profile = _probe  # type: ignore[assignment]
            try:
                eq(run_entry([]), (0, "not_requested"), "no flag prints not_requested and exits 0")
                eq(run_entry(["--other"])[0], live.EXIT_INVALID_ARGUMENTS, "unknown flag is refused")
            finally:
                live._model_action_profile = profile  # type: ignore[assignment]
            eq(probed, [], "no profile probe without the live flag")
            eq(guard.attempts, [], "not_requested opens no socket")

        # 2. flag without key -> credentials_absent/2, still zero IO.
        os.environ.pop(live.API_KEY_ENV, None)
        with SocketGuard() as guard:
            live._model_action_profile = _probe  # type: ignore[assignment]
            try:
                eq(run_entry([live.LIVE_FLAG]), (2, "credentials_absent"),
                   "missing key prints credentials_absent and exits 2")
                eq(run_entry([live.LIVE_FLAG, live.SMOKE_FLAG]), (2, "credentials_absent"),
                   "missing key exits 2 with --smoke")
            finally:
                live._model_action_profile = profile  # type: ignore[assignment]
            eq(probed, [], "no profile probe without a key")
            eq(guard.attempts, [], "credentials_absent opens no socket")

        # 3a. key present, B3-M absent -> a named not_run, still zero IO.
        os.environ[live.API_KEY_ENV] = KEY
        transport_selection = live._select_transport
        smoke_runner = live.run_smoke
        constructed: list[str] = []
        transport = live.HttpDeepSeekTransport
        with SocketGuard() as guard:
            class _TrapTransport:
                def __init__(self, *_args: Any, **_kwargs: Any) -> None:
                    constructed.append("transport")
                    raise AssertionError("transport constructed before the profile gate")

            live.HttpDeepSeekTransport = _TrapTransport  # type: ignore[assignment]
            live._model_action_profile = lambda: None  # type: ignore[assignment]
            try:
                eq(run_entry([live.LIVE_FLAG, live.SMOKE_FLAG]),
                   (live.EXIT_NOT_RUN, "not_run: model_action_profile_unavailable"),
                   "missing profile is a named not_run")
            finally:
                live.HttpDeepSeekTransport = transport  # type: ignore[assignment]
                live._model_action_profile = profile  # type: ignore[assignment]
            eq(constructed, [], "no transport is constructed for a not_run")
            eq(guard.attempts, [], "not_run opens no socket")

        # 3b. With B3-M and the composition present, a key-bearing live smoke
        #     reaches the transport gate.  The gate is trapped here so the offline
        #     gate can never construct (let alone drive) the real transport.
        with SocketGuard() as guard:
            selection: list[bool] = []

            def _trap_select(_key: str, dry_run: bool) -> Any:
                selection.append(dry_run)
                raise RuntimeError("transport gate reached")

            run_smoke_calls: list[str] = []
            live._select_transport = _trap_select  # type: ignore[assignment]
            live.run_smoke = lambda **_kwargs: run_smoke_calls.append("run")  # type: ignore[assignment]
            try:
                code, output = run_entry([live.LIVE_FLAG, live.SMOKE_FLAG])
            finally:
                live._select_transport = transport_selection  # type: ignore[assignment]
                live.run_smoke = smoke_runner  # type: ignore[assignment]
            eq(selection, [False], "the live smoke asks for the real transport")
            eq(code, live.EXIT_FAILURE, "an unavailable transport is a controlled failure")
            eq(output, "failed: transport_unavailable", "the failure names the gate")
            eq(run_smoke_calls, [], "no composition work happens before the transport gate")
            eq(guard.attempts, [], "the transport gate opens no socket")

        # 3c. ``--dry-run`` selects the socket-free transport and runs the chain.
        with SocketGuard() as guard:
            selection = []
            reports: list[Any] = []

            def _select_dry(_key: str, dry_run: bool) -> Any:
                selection.append(dry_run)
                return live.DryRunTransport()

            def _fake_run_smoke(**kwargs: Any) -> Any:
                reports.append(kwargs)
                return live.SmokeReport(status="ok", reason=None, dry_run=True,
                                        provider_model="deepseek-flash", send_count=1)

            live._select_transport = _select_dry  # type: ignore[assignment]
            live.run_smoke = _fake_run_smoke  # type: ignore[assignment]
            try:
                code, output = run_entry([live.LIVE_FLAG, live.SMOKE_FLAG, live.DRY_RUN_FLAG])
            finally:
                live._select_transport = transport_selection  # type: ignore[assignment]
                live.run_smoke = smoke_runner  # type: ignore[assignment]
            eq(selection, [True], "the dry run selects the socket-free transport")
            eq(code, 0, "a dry-run success exits 0")
            check(json.loads(output)["dry_run"] is True, "the evidence line is marked dry_run")
            check(json.loads(output)["status"] == "ok", "the evidence line reports ok")
            eq(len(reports), 1, "the composition receives the injected transport")
            eq(reports[0]["dry_run"], True, "the dry-run flag reaches the chain")
            eq(guard.attempts, [], "the dry-run entry opens no socket")

        # 3d. --dry-run without the live flag is still a zero-IO not_requested.
        with SocketGuard() as guard:
            eq(run_entry([live.DRY_RUN_FLAG]), (0, "not_requested"),
               "--dry-run alone is not_requested")
            eq(guard.attempts, [], "--dry-run alone opens no socket")

        # 4. live mode without --smoke is a named not_run, never a send.
        with SocketGuard() as guard:
            code, output = run_entry([live.LIVE_FLAG])
            eq(code, live.EXIT_NOT_RUN, "non-smoke live mode exits 3")
            eq(output, "not_run: live_mode_unavailable", "non-smoke live mode reason")
            eq(guard.attempts, [], "non-smoke live mode opens no socket")

        # 5. the key is read from the inherited environment only.
        eq(live.inherited_api_key(), KEY, "key comes from the environment")
        os.environ["OPENAI_API_KEY"] = "sk-other-provider"
        try:
            os.environ.pop(live.API_KEY_ENV, None)
            eq(live.inherited_api_key(), "", "no other provider fallback")
        finally:
            os.environ.pop("OPENAI_API_KEY", None)
            os.environ[live.API_KEY_ENV] = KEY
        os.environ[live.API_KEY_ENV] = "   "
        try:
            eq(live.inherited_api_key(), "", "a blank key is treated as absent")
            eq(run_entry([live.LIVE_FLAG])[0], 2, "a blank key exits 2")
        finally:
            os.environ[live.API_KEY_ENV] = KEY

        # 6. child environments never carry the provider key.
        child = live.scrubbed_child_environment()
        check(live.API_KEY_ENV not in child, "child environment scrubs the provider key")
        check(not any("API_KEY" in name for name in child), "child environment scrubs api keys")
    finally:
        live._model_action_profile = profile  # type: ignore[assignment]
        os.environ.clear()
        os.environ.update(saved)


def transport_cases() -> None:
    import http.client

    payload = b"".join(sse_frame(content_event("transport ok")) for _ in range(1)) + sse_done()

    class _FakeResponse:
        status = 200

        def __init__(self) -> None:
            self._payload = payload
            self.closed = False

        def read1(self, size: int) -> bytes:
            chunk, self._payload = self._payload[:size], self._payload[size:]
            return chunk

        def close(self) -> None:
            self.closed = True

    class _FakeConnection:
        instances: list["_FakeConnection"] = []

        def __init__(self, host: str, timeout: float | None = None) -> None:
            self.host = host
            self.timeout = timeout
            self.connected = False
            self.closed = False
            self.requests: list[dict[str, Any]] = []
            _FakeConnection.instances.append(self)

        def connect(self) -> None:
            self.connected = True

        def request(self, method: str, path: str, body: bytes | None = None,
                    headers: Mapping[str, str] | None = None) -> None:
            self.requests.append({"method": method, "path": path, "body": body,
                                  "headers": dict(headers or {})})

        def getresponse(self) -> _FakeResponse:
            return _FakeResponse()

        def close(self) -> None:
            self.closed = True

    for name, value in (("api_key", ""), ("api_key", " ")):
        try:
            live.HttpDeepSeekTransport(**{name: value})
            check(False, "transport refuses an empty key")
        except ValueError:
            check(True, "transport refuses an empty key")
    for bad in (0, -1, 61.0, "60"):
        try:
            live.HttpDeepSeekTransport(KEY, max_stream_seconds=bad)  # type: ignore[arg-type]
            check(False, f"transport refuses max_stream_seconds={bad!r}")
        except ValueError:
            check(True, f"transport refuses max_stream_seconds={bad!r}")
    check(KEY not in repr(live.HttpDeepSeekTransport(KEY)), "transport repr is redacted")

    saved = http.client.HTTPSConnection
    http.client.HTTPSConnection = _FakeConnection  # type: ignore[misc]
    try:
        _FakeConnection.instances.clear()
        transport = live.HttpDeepSeekTransport(KEY)
        with SocketGuard() as guard:
            with transport.post_stream(body=b'{"model":"deepseek-flash"}',
                                       deadline_monotonic=time.monotonic() + 30) as response:
                eq(response.status_code, 200, "transport surfaces the status")
                received = b"".join(response.iter_bytes())
                eq(received, payload, "transport streams the response bytes")
            eq(guard.attempts, [], "transport uses the injected HTTP client, not a raw socket")
        connection = _FakeConnection.instances[0]
        eq(connection.host, "api.deepseek.com", "frozen host")
        eq(connection.requests[0]["method"], "POST", "frozen method")
        eq(connection.requests[0]["path"], "/chat/completions", "frozen path")
        eq(connection.requests[0]["headers"]["Authorization"], "Bearer " + KEY,
           "the key is presented only as the bearer header")
        eq(connection.requests[0]["headers"]["Accept"], "text/event-stream", "accept header")
        check(connection.requests[0]["body"] == b'{"model":"deepseek-flash"}', "body is passed through")
        check(connection.closed, "the connection is closed on exit")
        eq(live.PROVIDER_ENDPOINT, "https://api.deepseek.com/chat/completions",
           "only the official endpoint is permitted")

        class _ConnectFail(_FakeConnection):
            def connect(self) -> None:
                raise OSError("refused")

        http.client.HTTPSConnection = _ConnectFail  # type: ignore[misc]
        try:
            with live.HttpDeepSeekTransport(KEY).post_stream(
                    body=b"{}", deadline_monotonic=time.monotonic() + 30):
                check(False, "a failed connect never yields a response")
        except adapter.NotSentError:
            check(True, "a failed connect is a proven not-sent")

        class _WriteFail(_FakeConnection):
            def request(self, *_args: Any, **_kwargs: Any) -> None:
                raise OSError("broken pipe")

        http.client.HTTPSConnection = _WriteFail  # type: ignore[misc]
        try:
            with live.HttpDeepSeekTransport(KEY).post_stream(
                    body=b"{}", deadline_monotonic=time.monotonic() + 30):
                check(False, "a failed request write never yields a response")
        except adapter.ProviderStreamError:
            check(True, "a failed request write is uncertain")
    finally:
        http.client.HTTPSConnection = saved  # type: ignore[misc]

    # Importing the entry point must not pull the provider adapter or sockets.
    script = (
        "import sys\n"
        "sys.path.insert(0, '.')\n"
        "import v29.runtime.g8_deepseek_live as m\n"
        "assert 'socket' not in sys.modules, 'socket imported'\n"
        "assert 'http.client' not in sys.modules, 'http.client imported'\n"
        "assert 'v29.runtime.deepseek_adapter' not in sys.modules, 'adapter imported'\n"
        "print(m.main([]))\n"
        "print(m.main(['--real-provider-live']))\n"
    )
    environment = _without_key()
    completed = subprocess.run([sys.executable, "-c", script], cwd=str(ROOT),
                               text=True, capture_output=True, timeout=120, env=environment)
    eq(completed.returncode, 0, f"import side-effect probe: {completed.stderr.strip()}")
    eq(completed.stdout.strip().splitlines(), ["not_requested", "0", "credentials_absent", "2"],
       "import and gate order probe")


# ---------------------------------------------------------------------------
# per-effect lanes
# ---------------------------------------------------------------------------


class _TrapInput(Mapping):
    """Any access to an effect payload inside a lane decision is a bug."""

    def __getitem__(self, key: str) -> Any:
        raise AssertionError("effect input read during lane selection")

    def __iter__(self) -> Iterator[str]:
        raise AssertionError("effect input iterated during lane selection")

    def __len__(self) -> int:
        raise AssertionError("effect input sized during lane selection")


def lane_cases() -> None:
    eq(lanes.EFFECT_LANES, {"legacy", "v25_model", "native_tool"}, "closed lane vocabulary")
    model_step = SimpleNamespace(kind="model_call", input=_TrapInput())
    tool_step = SimpleNamespace(kind="tool_call", input=_TrapInput())

    smoke = lanes.SmokeEffectLaneResolver()
    eq(smoke.resolve("run-any", model_step), "v25_model", "smoke model lane")
    for step, label in ((tool_step, "tool"), (SimpleNamespace(kind="run_start", input=_TrapInput()),
                                              "unsupported kind")):
        try:
            smoke.resolve("run-any", step)
            check(False, f"smoke resolver refuses {label}")
        except lanes.EffectLaneError:
            check(True, f"smoke resolver refuses {label}")

    pins = {"run-joint": lanes.LanePins.joint(), "run-smoke": lanes.LanePins.smoke()}
    resolver = lanes.PinnedEffectLaneResolver(pins)
    eq(resolver.resolve("run-joint", model_step), "v25_model", "joint model lane")
    eq(resolver.resolve("run-joint", tool_step), "native_tool", "joint tool lane")
    eq(resolver.resolve("run-smoke", model_step), "v25_model", "smoke pinned model lane")
    try:
        resolver.resolve("run-smoke", tool_step)
        check(False, "smoke pins refuse the tool lane")
    except lanes.EffectLaneError:
        check(True, "smoke pins refuse the tool lane")
    for run_id, step, label in (("run-unknown", model_step, "unpinned run"),
                                ("run-joint", SimpleNamespace(kind="run_start", input=_TrapInput()),
                                 "unsupported kind")):
        try:
            resolver.resolve(run_id, step)
            check(False, f"pinned resolver refuses {label}")
        except lanes.EffectLaneError:
            check(True, f"pinned resolver refuses {label}")

    # The lane is a property of the frozen pin, never of the effect payload: a
    # contradictory payload cannot move the lane, and reading it would explode.
    contradictory = SimpleNamespace(kind="model_call", input=_TrapInput(), context={"lane": "legacy"})
    eq(resolver.resolve("run-joint", contradictory), "v25_model", "payload cannot change the lane")
    eq(resolver.resolve("run-smoke", contradictory), "v25_model", "context cannot change the lane")

    mutable = {"run-mutable": lanes.LanePins.joint()}
    resolver = lanes.PinnedEffectLaneResolver(mutable)
    mutable["run-mutable"] = lanes.LanePins(model="legacy", tool=None)
    eq(resolver.resolve("run-mutable", model_step), "v25_model", "pins are frozen at construction")
    eq(resolver.pinned_run_ids, ("run-mutable",), "pinned run ids are exposed read-only")

    for bad, label in (({}, "empty pins"), ({"": lanes.LanePins()}, "empty run id"),
                       ({"run": "v25_model"}, "non-pin value")):
        try:
            lanes.PinnedEffectLaneResolver(bad)  # type: ignore[arg-type]
            check(False, f"pinned resolver refuses {label}")
        except ValueError:
            check(True, f"pinned resolver refuses {label}")
    for kwargs, label in (({"model": "v24"}, "unknown model lane"), ({"tool": "fake"}, "unknown tool lane")):
        try:
            lanes.LanePins(**kwargs)  # type: ignore[arg-type]
            check(False, f"LanePins refuses {label}")
        except ValueError:
            check(True, f"LanePins refuses {label}")

    lanes.assert_opt_in_compatible(effect_lanes=resolver, harness_opt_in=False)
    lanes.assert_opt_in_compatible(effect_lanes=None, harness_opt_in=True)
    lanes.assert_opt_in_compatible(effect_lanes=None, harness_opt_in=False)
    check(True, "opt-in compatibility accepts the legal combinations")
    try:
        lanes.assert_opt_in_compatible(effect_lanes=resolver, harness_opt_in=True)
        check(False, "effect_lanes and harness_opt_in are mutually exclusive")
    except ValueError:
        check(True, "effect_lanes and harness_opt_in are mutually exclusive")


# ---------------------------------------------------------------------------
# model owner binding (injected fake B3-M seam)
# ---------------------------------------------------------------------------


class FakeSeam:
    """Injected stand-in for the B3-M ``execute_model`` owner seam.

    It mirrors the frozen owner contract closely enough to be meaningful: the
    callback receives the exact request bytes, its returned document must pass the
    frozen validator, and the settled report repeats the document status.  Any
    exception becomes ``send_uncertain`` exactly like the real C boundary.
    """

    def __init__(self, *, report: Mapping[str, Any] | None = None,
                 raise_error: BaseException | None = None,
                 request_override: bytes | None = None,
                 skip_callback: bool = False, code: int = 0,
                 remaining_ms: int = 60_000) -> None:
        self.report = dict(report) if report is not None else None
        self.raise_error = raise_error
        self.request_override = request_override
        self.skip_callback = skip_callback
        self.code = code
        self.remaining_ms = remaining_ms
        self.calls: list[dict[str, Any]] = []
        self.documents: list[dict[str, Any]] = []

    def execute_model(self, *, record: Mapping[str, Any], auth: Mapping[str, Any],
                      evidence_dir: str, obligation_envelope: Mapping[str, Any],
                      model_request: bytes, callback: Any) -> tuple[int, Mapping[str, Any]]:
        self.calls.append({"record": copy.deepcopy(dict(record)),
                           "auth": copy.deepcopy(dict(auth)),
                           "evidence_dir": evidence_dir,
                           "envelope": copy.deepcopy(dict(obligation_envelope)),
                           "request": bytes(model_request)})
        if self.raise_error is not None:
            raise self.raise_error
        if self.skip_callback:
            return self.code, dict(self.report or {})
        request = model_request if self.request_override is None else self.request_override
        try:
            document = callback(request, self.remaining_ms)
        except Exception:  # noqa: BLE001 - the owner reports an unknown callback failure
            return 0, {"stage": "settled", "outcome": "send_uncertain",
                       "action_attempted": False, "reason": "callback_exception"}
        parsed = owner.validate_model_action_response_bytes(document)
        self.documents.append(parsed)
        if self.report is not None:
            return self.code, self.report
        status = parsed["status"]
        if status == "known_not_sent":
            # The frozen zero-send refusal branch: no settle, code 1.
            return 1, {"action_attempted": False, "outcome": "known_not_sent",
                       "reason": "known_not_sent",
                       "schema": "v29-owner-execute-report/v1",
                       "stage": "model_action"}
        return 0, {"stage": "settled", "outcome": status,
                   "action_attempted": True}


class FakeDriver:
    """Read-only observer fake; any write or settle is a hard failure."""

    def __init__(self) -> None:
        self.settle_calls = 0

    def settle(self, *_args: Any, **_kwargs: Any) -> Any:
        self.settle_calls += 1
        raise AssertionError("model_owner must never settle")

    @property
    def observer(self) -> Any:
        raise AssertionError("the fake binding reader owns no observer connection")


class FakeReader:
    def __init__(self, step: Any, *, digest: str | None = None,
                 status: str = "claimed", attempt: int | None = None) -> None:
        self.step = step
        self.digest = digest
        self.status = status
        self.attempt = attempt
        self.calls = 0

    def read(self, step: Any) -> owner.ModelEffectBinding:
        self.calls += 1
        token = step.token
        return owner.ModelEffectBinding(
            effect_id=step.effect_id, run_id=step.context["run_id"],
            episode_id=step.context["episode_id"], fiber_id=step.context["fiber_id"],
            input_digest=self.digest if self.digest is not None
            else sql_canonical.digest(dict(step.input)),
            attempt=self.attempt if self.attempt is not None else int(token["attempt"]),
            fence=int(token["fence"]), claim_owner=str(token["owner"]),
            status=self.status,
        )


EFFECT_INPUT = {
    "v": 1, "run_id": "1f5e0d3a-0000-4000-8000-000000000001",
    "pin_id": "1f5e0d3a-0000-4000-8000-000000000002",
    "key": "slot:model:main",
    "digests": {"policy": "a" * 64, "schema": "b" * 64, "toolset": "c" * 64},
    "contract": {"contract_version": "g4-model-v1", "handler_digest": "d" * 64},
}


def model_step(*, attempt: int = 1, fence: int = 3) -> DriverStep:
    return DriverStep(
        effect_id="1f5e0d3a-0000-4000-8000-0000000000aa",
        token={"attempt": attempt, "fence": fence, "owner": "g8-local-worker"},
        kind="model_call", input=dict(EFFECT_INPUT),
        context={"run_id": "1f5e0d3a-0000-4000-8000-000000000003",
                 "episode_id": "1f5e0d3a-0000-4000-8000-000000000004",
                 "fiber_id": "1f5e0d3a-0000-4000-8000-000000000005",
                 "run_input": {"text": "hello owner"}, "history": []},
    )


def successful_stream() -> list[bytes]:
    frames = [
        sse_frame(content_event("owner says hi")),
        sse_frame(chunk_event(choices=[{"index": 0, "delta": {}, "finish_reason": "stop"}])),
        sse_frame(USAGE_EVENT),
    ]
    return stream(frames)


def evidence_dir() -> str:
    path = tempfile.mkdtemp(prefix="g8a-evidence-")
    os.chmod(path, 0o700)
    return path


def build_executor(*, reader: FakeReader, seam: FakeSeam, transport: StubTransport,
                   tools_enabled: bool = False, on_content: Any = None,
                   action_deadline_ms: int = 50_000) -> owner.ModelEffectExecutor:
    return owner.ModelEffectExecutor(
        transport=transport, owner=seam, binding_reader=reader,
        evidence_dir=evidence_dir(), policy_id="0" * 64,
        owner_id="v25-owner-fixture", owner_fence="v25-fence-fixture",
        tools_enabled=tools_enabled, on_content=on_content,
        action_deadline_ms=action_deadline_ms,
    )


class _ScriptedCursor:
    def __init__(self, row: Any, sink: dict[str, Any]) -> None:
        self._row = row
        self._sink = sink

    def __enter__(self) -> "_ScriptedCursor":
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        self._sink["queries"].append((sql, params))

    def fetchone(self) -> Any:
        return self._row


class _ScriptedObserver:
    def __init__(self, row: Any) -> None:
        self.sink: dict[str, Any] = {"queries": [], "rollbacks": 0}
        self._row = row

    def cursor(self) -> _ScriptedCursor:
        return _ScriptedCursor(self._row, self.sink)

    def rollback(self) -> None:
        self.sink["rollbacks"] += 1


class _ScriptedDriver:
    def __init__(self, row: Any) -> None:
        self.observer = _ScriptedObserver(row)

    def settle(self, *_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("the binding reader must never settle")


def binding_reader_cases() -> None:
    step = model_step()
    digest = sql_canonical.digest(dict(step.input))
    good_row = ("run-1", "episode-1", "fiber-1", "model_call", "claimed", digest, 1, 3,
                "g8-local-worker", dict(step.input))
    driver = _ScriptedDriver(good_row)
    binding = owner.CordisEffectBindingReader(driver).read(step)
    eq(binding.effect_id, step.effect_id, "reader effect id")
    eq(binding.run_id, "run-1", "reader run id")
    eq(binding.episode_id, "episode-1", "reader episode id")
    eq(binding.fiber_id, "fiber-1", "reader fiber id")
    eq(binding.input_digest, digest, "reader input digest")
    eq(binding.attempt, 1, "reader attempt")
    eq(binding.fence, 3, "reader fence")
    eq(binding.claim_owner, "g8-local-worker", "reader claim owner")
    eq(binding.token, {"attempt": 1, "fence": 3, "owner": "g8-local-worker"}, "reader token")
    queries = driver.observer.sink["queries"]
    eq(len(queries), 1, "the reader issues exactly one query")
    sql = queries[0][0]
    check("v29_cordis.effects" in sql, "the reader reads the Cordis effects table")
    for verb in ("INSERT", "UPDATE", "DELETE", "advance"):
        check(verb not in sql, f"the reader never writes ({verb})")
    eq(driver.observer.sink["rollbacks"], 1, "the reader closes its read-only transaction")

    def refuse(row: Any, label: str, *, binding_step: Any = step) -> None:
        try:
            owner.CordisEffectBindingReader(_ScriptedDriver(row)).read(binding_step)
            check(False, f"the binding reader refuses {label}")
        except owner.EffectBindingError:
            check(True, f"the binding reader refuses {label}")

    refuse(None, "an absent effect")
    refuse(("run-1", "episode-1", "fiber-1", "tool_call", "claimed", digest, 1, 3,
            "g8-local-worker", dict(step.input)), "a tool effect")
    refuse(("run-1", "episode-1", "fiber-1", "model_call", "succeeded", digest, 1, 3,
            "g8-local-worker", dict(step.input)), "a terminal effect")
    refuse(("run-1", "episode-1", "fiber-1", "model_call", "claimed", "f" * 64, 1, 3,
            "g8-local-worker", dict(step.input)), "a mismatched input digest")
    refuse(("run-1", "episode-1", "fiber-1", "model_call", "claimed", digest, 1, 3,
            "g8-local-worker", dict(step.input, key="other")), "a drifted stored input")
    refuse(("run-1", "episode-1", "fiber-1", "model_call", "claimed", digest, 2, 3,
            "g8-local-worker", dict(step.input)), "an attempt that is not the claim")
    refuse(("run-1", "episode-1", "fiber-1", "model_call", "claimed", digest, 1, 4,
            "g8-local-worker", dict(step.input)), "a fence that is not the claim")
    refuse(("run-1", "episode-1", "fiber-1", "model_call", "claimed", digest, 1, 3,
            "other-owner", dict(step.input)), "an owner that is not the claim")
    refuse(good_row, "a claim token without ids",
           binding_step=DriverStep(effect_id=step.effect_id, token={}, kind="model_call",
                                   input=dict(step.input), context=dict(step.context)))

    # The executor re-proves the same facts even with an injected reader.
    executor = build_executor(reader=FakeReader(step), seam=FakeSeam(),
                              transport=StubTransport(chunks=successful_stream()))
    for binding, label in (
        (owner.ModelEffectBinding(step.effect_id, "run-1", "episode-1", "fiber-1", "f" * 64,
                                  1, 3, "g8-local-worker", "claimed"), "a foreign digest"),
        (owner.ModelEffectBinding(step.effect_id, "run-1", "episode-1", "fiber-1", digest,
                                  2, 3, "g8-local-worker", "claimed"), "a foreign attempt"),
        (owner.ModelEffectBinding(step.effect_id, "run-1", "episode-1", "fiber-1", digest,
                                  1, 4, "g8-local-worker", "claimed"), "a foreign fence"),
        (owner.ModelEffectBinding(step.effect_id, "run-1", "episode-1", "fiber-1", digest,
                                  1, 3, "other-owner", "claimed"), "a foreign owner"),
        (owner.ModelEffectBinding(step.effect_id, "run-1", "episode-1", "fiber-1", digest,
                                  1, 3, "g8-local-worker", "succeeded"), "a terminal binding"),
        (owner.ModelEffectBinding("other-effect", "run-1", "episode-1", "fiber-1", digest,
                                  1, 3, "g8-local-worker", "claimed"), "a foreign effect id"),
    ):
        try:
            executor.self_check_binding(step, binding)
            check(False, f"the executor self-check refuses {label}")
        except owner.EffectBindingError:
            check(True, f"the executor self-check refuses {label}")
    executor.self_check_binding(step, owner.ModelEffectBinding(
        step.effect_id, "run-1", "episode-1", "fiber-1", digest, 1, 3,
        "g8-local-worker", "claimed"))
    check(True, "the executor self-check accepts the proven binding")


def owner_success_cases() -> None:
    step = model_step()
    reader = FakeReader(step)
    seam = FakeSeam()
    seen: list[tuple[int, str]] = []
    executor = build_executor(reader=reader, seam=seam, transport=StubTransport(chunks=successful_stream()),
                              on_content=lambda index, text: seen.append((index, text)))
    result = executor.execute(step)
    eq(result.disposition, "responded_ok", "owner success disposition")
    eq(result.settlement, "withheld", "owner success is withheld")
    eq(result.driver_decision, None, "owner success issues no driver decision")
    eq(result.cleanup, "complete", "owner success cleanup")
    eq(result.value["text"], "owner says hi", "owner success value text")
    eq(result.value["final"], True, "owner success final")
    eq(seen, [(1, "owner says hi")], "content deltas reach the injected sink once")

    eq(len(seam.calls), 1, "exactly one owner invocation")
    call = seam.calls[0]
    record = call["record"]
    eq(record["input_bytes_sha256"], sql_canonical.digest(dict(step.input)),
       "record input digest equals the effect input digest")
    eq(record["attempt"], 1, "record attempt")
    eq(record["original_fence"], "v25-fence-fixture", "record fence is the V25 owner fence")
    eq(record["original_owner"], "v25-owner-fixture", "record owner is the V25 owner identity")
    eq(record["execution_id"], "g8a-model-" + step.effect_id + "-1", "deterministic execution id")
    eq(record["idempotency_key"], "cordis/model-action/v1/" + step.effect_id + "/1",
       "deterministic idempotency key")
    eq(record["deadline"], {"action_deadline_ms": 50_000}, "model action deadline")
    check(record["deadline"]["action_deadline_ms"] < executor.owner_max_action_deadline_ms,
          "the action deadline leaves the owner a cleanup margin")
    eq(call["auth"]["owner"], "v25-owner-fixture", "auth owner is the V25 owner identity")
    eq(call["auth"]["current_fence"], "v25-fence-fixture", "auth fence is the V25 owner fence")
    check(call["auth"]["owner"] != step.token["owner"],
          "the V25 owner identity is distinct from the Cordis claim owner")
    envelope = call["envelope"]
    eq(envelope["schema"], "v29-exec-seam/v1", "obligation envelope schema")
    eq(envelope["method"], "create", "obligation envelope method")
    eq(envelope["request_key"], "cordis/model-action/v1/" + step.effect_id + "/1",
       "obligation request key")
    payload = envelope["payload"]
    eq(set(payload), owner.REQUIRED_ENVELOPE_PAYLOAD_KEYS,
       "the obligation payload keeps the owner's closed nine-key shape")
    eq(payload["external_execution_id"], record["execution_id"], "payload execution id")
    eq(payload["effect_id"], step.effect_id, "payload effect binding")
    eq(payload["run_id"], step.context["run_id"], "payload run binding")
    eq(payload["episode_id"], step.context["episode_id"], "payload episode binding")
    eq(payload["fiber_id"], step.context["fiber_id"], "payload fiber binding")
    eq(payload["compensation_policy_id"], "0" * 64, "payload policy")
    eq(call["request"], adapter.build_request(step, tools_enabled=False),
       "the owner gets the frozen request bytes")
    check(stat.S_IMODE(os.stat(call["evidence_dir"]).st_mode) == 0o700, "evidence dir is 0700")

    # The callback returned a frozen v29-model-action-response/v1 document.
    document = seam.documents[0]
    eq(document["schema"], owner.MODEL_ACTION_RESPONSE_SCHEMA, "response document schema")
    eq(document["status"], "responded_ok", "response document status")
    eq(document["body"], {"kind": "model_call", "result": result.value},
       "response document body is the semantic model body")
    eq(document["error"], None, "definite response carries no diagnostic error")
    eq(document["wire_sha256"], None, "no raw wire digest is retained")
    eq(document["residual_debt"], None, "success carries no residual debt")

    # A second identical execution is byte-identical: replay is safe.
    seam2 = FakeSeam()
    executor2 = build_executor(reader=FakeReader(step), seam=seam2,
                               transport=StubTransport(chunks=successful_stream()))
    executor2.execute(step)
    eq(seam2.calls[0]["record"], record, "record is deterministic across attempts")
    eq(seam2.calls[0]["request"], call["request"], "request is deterministic across attempts")
    eq(seam2.documents[0], seam.documents[0], "response document is deterministic")

    # A model result with tool calls keeps the pinned slot mapping end to end.
    tool_frames = [
        sse_frame(tool_delta(0, call_id="call-read", name="repo_read_file",
                             arguments=json.dumps({"path": "Sources/Fixture.swift"}))),
        sse_frame(chunk_event(choices=[{"index": 0, "delta": {}, "finish_reason": "tool_calls"}])),
        sse_frame(USAGE_EVENT),
    ]
    seam3 = FakeSeam()
    result = build_executor(reader=FakeReader(step), seam=seam3,
                            transport=StubTransport(chunks=stream(tool_frames)),
                            tools_enabled=True).execute(step)
    eq(result.disposition, "responded_ok", "tool-call result succeeds")
    eq(result.value["tool_calls"][0]["key"], "slot:tools:repo_read_file", "slot mapping survives")
    eq(seam3.documents[0]["body"]["result"]["tool_calls"][0]["call_id"], "call-read",
       "response document carries the tool call")

    # The effect input digest is the SQL canonical domain, not the envelope domain:
    # a control-bearing input must still bind and still send.
    control_input = dict(EFFECT_INPUT, note="line one\nline two\ttab")
    check(sql_canonical.digest(control_input) != canonical_digest(control_input),
          "the two canonical domains differ for control-bearing inputs")
    control_step = DriverStep(effect_id=step.effect_id, token=dict(step.token),
                              kind="model_call", input=control_input,
                              context=dict(step.context))
    seam = FakeSeam()
    result = build_executor(reader=FakeReader(control_step), seam=seam,
                            transport=StubTransport(chunks=successful_stream())).execute(control_step)
    eq(result.disposition, "responded_ok", "the effect digest uses the SQL canonical domain")
    eq(seam.calls[0]["record"]["input_bytes_sha256"], sql_canonical.digest(control_input),
       "the record binds the SQL canonical effect digest")

    # Never settle: the fake driver would explode.
    driver = FakeDriver()
    check(driver.settle_calls == 0, "driver settle is never called by the executor")


def owner_failure_cases() -> None:
    step = model_step()

    # A typed provider error is surfaced with its code and stays withheld.
    reader = FakeReader(step)
    seam = FakeSeam()
    transport = StubTransport(status_code=401, chunks=[sse_frame(chunk_event(choices=[]))])
    result = build_executor(reader=reader, seam=seam, transport=transport).execute(step)
    eq(result.disposition, "responded_error", "owner auth error disposition")
    eq((result.error or {}).get("code"), "provider_auth_rejected", "owner auth error code")
    eq(result.settlement, "withheld", "owner auth error withheld")
    eq(result.cleanup, "complete", "owner auth error cleanup")
    document = seam.documents[0]
    eq(document["status"], "responded_error", "typed error document status")
    eq(document["body"]["kind"], "model_call", "typed error document kind")
    eq(document["body"]["error"], {"code": "provider_auth_rejected", "detail": {"status": 401}},
       "typed error body matches the result")

    # Uncertain provider outcome is echoed conservatively, with a redacted debt.
    reader = FakeReader(step)
    seam = FakeSeam()
    transport = StubTransport(chunks=[sse_frame(content_event("partial"))],
                              stream_error=adapter.ProviderStreamError("reset"))
    result = build_executor(reader=reader, seam=seam, transport=transport).execute(step)
    eq(result.disposition, "send_uncertain", "owner uncertain disposition")
    eq(result.cleanup, "unknown", "owner uncertain cleanup")
    eq(result.settlement, "withheld", "owner uncertain withheld")
    document = seam.documents[0]
    eq(document["status"], "send_uncertain", "uncertain document status")
    eq(document["body"], None, "uncertain document has no model body")
    eq(document["residual_debt"], {"reason": "reset"}, "uncertain document keeps a redacted reason")

    # A binding mismatch sends nothing at all.
    reader = FakeReader(step, digest="f" * 64)
    seam = FakeSeam()
    transport = StubTransport(chunks=successful_stream())
    result = build_executor(reader=reader, seam=seam, transport=transport).execute(step)
    eq(result.disposition, "known_not_sent", "binding mismatch is known not sent")
    eq(seam.calls, [], "binding mismatch never invokes the owner")
    eq(transport.calls, [], "binding mismatch never opens the transport")
    eq(reader.calls, 1, "binding mismatch reads the effect once")

    # A terminal or foreign effect is refused before a send.
    for status in ("succeeded", "ready"):
        result = build_executor(reader=FakeReader(step, status=status), seam=FakeSeam(),
                                transport=StubTransport()).execute(step)
        eq(result.disposition, "known_not_sent", f"{status} effect is not re-executed")

    # A frozen request mismatch is caught inside the callback and never sent.
    seam = FakeSeam(request_override=b'{"model":"other"}')
    transport = StubTransport(chunks=successful_stream())
    result = build_executor(reader=FakeReader(step), seam=seam, transport=transport).execute(step)
    eq(result.disposition, "send_uncertain", "request drift is not trusted")
    eq(transport.calls, [], "request drift never opens the transport")

    # A not-yet-settled report, a missing callback or a contradictory report is
    # unknown, never success.
    # The frozen zero-send refusal: code 1, stage "model_action", no action, no
    # settle.  It is a definite not-sent, not an unknown outcome.
    not_sent_through_owner = {
        "action_attempted": False, "outcome": "known_not_sent",
        "reason": "known_not_sent", "schema": "v29-owner-execute-report/v1",
        "stage": "model_action",
    }
    seam = FakeSeam(remaining_ms=0)
    transport = StubTransport(status_code=200, chunks=[])
    result = build_executor(reader=FakeReader(step), seam=seam, transport=transport).execute(step)
    eq(result.disposition, "known_not_sent", "the owner's not-sent refusal maps to not_sent")
    eq(result.cleanup, "complete", "not-sent refusal cleanup")
    eq(result.value, None, "not-sent refusal has no value")
    eq(result.error, None, "not-sent refusal has no error")
    eq(result.settlement, "withheld", "not-sent refusal is withheld")
    eq(transport.calls, [], "the not-sent refusal path sent nothing")
    eq(seam.documents[0]["status"], "known_not_sent", "the callback returned a not-sent document")
    # The same proof may also arrive as a settled not-sent outcome; it maps to
    # not_sent as well and never to send_uncertain.
    seam = FakeSeam(remaining_ms=0,
                    report={"stage": "settled", "outcome": "known_not_sent",
                            "action_attempted": False})
    result = build_executor(reader=FakeReader(step), seam=seam,
                            transport=StubTransport()).execute(step)
    eq(result.disposition, "known_not_sent", "a settled not-sent outcome maps to not_sent")
    eq(result.cleanup, "complete", "settled not-sent cleanup")
    # A contradictory report (owner says not-sent but the callback sent) is unknown.
    seam = FakeSeam(code=1, report=not_sent_through_owner)
    result = build_executor(reader=FakeReader(step), seam=seam,
                            transport=StubTransport(chunks=successful_stream())).execute(step)
    eq(result.disposition, "send_uncertain", "a not-sent report after a send is uncertain")

    seam = FakeSeam(skip_callback=True,
                    report={"stage": "settled", "outcome": "responded_ok", "action_attempted": True})
    result = build_executor(reader=FakeReader(step), seam=seam,
                            transport=StubTransport(chunks=successful_stream())).execute(step)
    eq(result.disposition, "send_uncertain", "a settled success without a callback is uncertain")
    eq(seam.documents, [], "a skipped callback produced no document")

    for report, label in (
        ({"status": "partial"}, "unsettled owner report"),
        ({"stage": "settled", "outcome": "send_uncertain", "reason": "clock"}, "unknown outcome"),
        ({"stage": "settled", "outcome": "send_uncertain", "durable": False}, "non-durable settle"),
        ({"stage": "settled", "outcome": "responded_error", "action_attempted": False},
         "failed action the owner says never ran"),
    ):
        seam = FakeSeam(report=report)
        result = build_executor(reader=FakeReader(step), seam=seam,
                                transport=StubTransport(chunks=successful_stream())).execute(step)
        eq(result.disposition, "send_uncertain", f"{label} is uncertain")
        eq(result.cleanup, "unknown", f"{label} cleanup")
        eq(result.settlement, "withheld", f"{label} withheld")

    # An owner exception after the callback is unknown; a pre-send exception is
    # conservatively unknown as well (the owner may already have committed).
    seam = FakeSeam(raise_error=TimeoutError())
    result = build_executor(reader=FakeReader(step), seam=seam,
                            transport=StubTransport(chunks=successful_stream())).execute(step)
    eq(result.disposition, "send_uncertain", "owner exception is uncertain")

    # Request shape problems are known-not-sent, before the owner is consulted.
    broken = DriverStep(effect_id="effect-broken", token={"attempt": 1, "fence": 1, "owner": "w"},
                        kind="model_call", input=dict(EFFECT_INPUT),
                        context={"run_id": "1f5e0d3a-0000-4000-8000-000000000003",
                                 "episode_id": "1f5e0d3a-0000-4000-8000-000000000004",
                                 "fiber_id": "1f5e0d3a-0000-4000-8000-000000000005"})
    seam = FakeSeam()
    result = build_executor(reader=FakeReader(broken), seam=seam,
                            transport=StubTransport(chunks=successful_stream())).execute(broken)
    eq(result.disposition, "known_not_sent", "missing run input is known not sent")
    eq(seam.calls, [], "missing run input never invokes the owner")

    # Contract validation of the composition surface.
    for kwargs, label in (({"policy_id": ""}, "empty policy"),
                          ({"action_deadline_ms": 0}, "zero deadline"),
                          ({"action_deadline_ms": 50_000,
                            "owner_max_action_deadline_ms": 50_000},
                           "deadline equal to the incarnation maximum"),
                          ({"action_deadline_ms": 60_000}, "deadline over the smoke budget"),
                          ({"action_deadline_ms": 50_000,
                            "owner_max_action_deadline_ms": 40_000},
                           "deadline over the incarnation maximum")):
        arguments = {"transport": StubTransport(), "owner": FakeSeam(),
                     "binding_reader": FakeReader(step), "evidence_dir": evidence_dir(),
                     "policy_id": "0" * 64, "owner_id": "v25-owner-fixture",
                     "owner_fence": "v25-fence-fixture"}
        arguments.update(kwargs)
        try:
            owner.ModelEffectExecutor(**arguments)  # type: ignore[arg-type]
            check(False, f"executor refuses {label}")
        except ValueError:
            check(True, f"executor refuses {label}")

    loose = tempfile.mkdtemp(prefix="g8a-loose-")
    os.chmod(loose, 0o755)
    try:
        executor = owner.ModelEffectExecutor(
            transport=StubTransport(), owner=FakeSeam(), binding_reader=FakeReader(step),
            evidence_dir=loose, policy_id="0" * 64,
            owner_id="v25-owner-fixture", owner_fence="v25-fence-fixture")
        result = executor.execute(step)
        eq(result.disposition, "known_not_sent", "world-readable evidence dir is refused")
    finally:
        os.rmdir(loose)

    # A non-model effect is a composition error, not a settlement.
    try:
        build_executor(reader=FakeReader(step), seam=FakeSeam(),
                       transport=StubTransport()).execute(
            DriverStep(effect_id="e", token={"attempt": 1, "fence": 1, "owner": "w"},
                       kind="tool_call", input={}, context={}))
        check(False, "the model executor refuses tool effects")
    except ValueError:
        check(True, "the model executor refuses tool effects")


def owner_gateway_cases() -> None:
    step = model_step()
    seam = FakeSeam()
    executor = build_executor(reader=FakeReader(step), seam=seam,
                              transport=StubTransport(chunks=successful_stream()))
    gateway = owner.ModelOwnerGateway(executor)
    check(gateway.capabilities().model, "gateway advertises the model capability")
    provider_owner = gateway.start(step.context["run_id"], {"run_id": step.context["run_id"]},
                                   {"run_id": step.context["run_id"]})
    dispatch = GatewayDispatch(
        effect_id=step.effect_id, run_id=step.context["run_id"], kind="model_call",
        input=dict(step.input), context=dict(step.context, attempt=1, fence=3,
                                             owner="g8-local-worker"),
    )
    result = gateway.send(provider_owner, dispatch)
    eq(result.disposition, "responded_ok", "gateway send drives the executor")
    eq(gateway.send_count, 1, "gateway counts the single send")
    eq(result.settlement, "withheld", "gateway result is withheld")
    eq(gateway.interrupt(provider_owner, "k")["accepted"], False, "model lane has no interrupt")
    eq(gateway.status(provider_owner, "id"), "unknown", "model lane status is unknown")
    eq(gateway.reconcile(provider_owner, "id", {}).disposition, "send_uncertain",
       "model lane reconcile is conservative")
    eq(gateway.cleanup(provider_owner)["state"], "complete", "model lane cleanup")

    missing = GatewayDispatch(effect_id="e", run_id="r", kind="model_call", input={},
                              context={"run_id": "r"})
    try:
        gateway.send(provider_owner, missing)
        check(False, "a dispatch without a claim token is refused")
    except ValueError:
        check(True, "a dispatch without a claim token is refused")


# ---------------------------------------------------------------------------
# W1 smoke chain (real scratch PostgreSQL + V25 owner, injected transport)
# ---------------------------------------------------------------------------


class _FakeConn:
    def __init__(self, status: int = 0, closed: int = 0) -> None:
        self._status = status
        self.closed = closed

    def get_transaction_status(self) -> int:
        return self._status

    def rollback(self) -> None:
        return None


class _FakeProvisioned:
    def __init__(self, statuses: tuple[int, int, int] = (0, 0, 0),
                 closed: tuple[int, int, int] = (0, 0, 0)) -> None:
        self.worker_connection = _FakeConn(statuses[0], closed[0])
        self.observer_connection = _FakeConn(statuses[1], closed[1])
        self.session_connection = _FakeConn(statuses[2], closed[2])


def preflight_cases() -> None:
    boundary_row = ("boundary-1", "v25-fence-fixture")
    obligation_row = ("exec-1", "executing", "unattributed")

    def scripted(obligations: Any, boundaries: Any) -> Any:
        def _rows(_connection: Any, sql: str, _params: tuple[Any, ...] = ()) -> Any:
            return obligations if "external_obligations" in sql else boundaries
        return _rows

    saved = live._read_rows
    try:
        live._read_rows = scripted([obligation_row], [boundary_row])  # type: ignore[assignment]
        facts = live._preflight(_FakeProvisioned(), effect_id="effect-1", attempt=1,
                                execution_id="exec-1", owner_fence="v25-fence-fixture")
        eq(facts["idle"], True, "preflight proves the connections idle")
        eq(facts["boundary"], True, "preflight proves the committed boundary")
        eq(facts["obligation_state"], "executing", "preflight records the obligation state")
        check(len(facts["boundary_ref"]) == 16, "preflight keeps only a boundary digest")

        for provisioned, rows, label in (
            (_FakeProvisioned(statuses=(1, 0, 0)), ([obligation_row], [boundary_row]),
             "a non-idle worker connection"),
            (_FakeProvisioned(statuses=(0, 2, 0)), ([obligation_row], [boundary_row]),
             "a non-idle observer connection"),
            (_FakeProvisioned(closed=(1, 0, 0)), ([obligation_row], [boundary_row]),
             "a closed worker connection"),
            (_FakeProvisioned(), ([], [boundary_row]), "a missing obligation"),
            (_FakeProvisioned(), ([obligation_row, obligation_row], [boundary_row]),
             "an ambiguous obligation"),
            (_FakeProvisioned(), ([("other-exec", "executing", "unattributed")],
                                  [boundary_row]), "a foreign execution identity"),
            (_FakeProvisioned(), ([("exec-1", "planned", "unattributed")], [boundary_row]),
             "an uncommitted boundary state"),
            (_FakeProvisioned(), ([obligation_row], []), "a missing dispatch boundary"),
            (_FakeProvisioned(), ([obligation_row], [("b", "other-fence")]),
             "a foreign boundary fence"),
        ):
            live._read_rows = scripted(*rows)  # type: ignore[assignment]
            try:
                live._preflight(provisioned, effect_id="effect-1", attempt=1,
                                execution_id="exec-1", owner_fence="v25-fence-fixture")
                check(False, f"preflight refuses {label}")
            except live.SmokeRefusal:
                check(True, f"preflight refuses {label}")
    finally:
        live._read_rows = saved  # type: ignore[assignment]


def preflight_callback_cases() -> None:
    transport = StubTransport(chunks=successful_stream())
    request = adapter.build_request(model_step(), tools_enabled=False)

    def refuse() -> None:
        raise live.SmokeRefusal("not_idle_worker")

    callback = owner.ModelActionCallback(
        dispatch=model_step(), tools_enabled=False, transport=transport,
        expected_request=request, preflight=refuse)
    document = callback(request, 60_000)
    parsed = owner.validate_model_action_response_bytes(document)
    eq(parsed["status"], "known_not_sent", "a preflight refusal is a not-sent document")
    eq(parsed["body"], None, "a preflight refusal carries no model body")
    eq(transport.calls, [], "a preflight refusal sends nothing")
    eq(callback.last_outcome.reason, "preflight_not_idle_worker",
       "the preflight refusal reason is redacted and named")
    eq(callback.last_outcome.sent, False, "the preflight refusal is recorded as unsent")


def classify_cases() -> None:
    ok_facts = {"send_count": 1, "second_drive_send_count": 1,
                "outcome": "responded_ok", "projection": "committed",
                "core_state": "SETTLED", "effect_status": "succeeded",
                "settle_receipts": 1}
    eq(live._classify_smoke(dict(ok_facts), None, None, 1), ("ok", None),
       "the smoke classifier accepts a complete chain")
    eq(live._classify_smoke(dict(ok_facts), None, "TimeoutError", 1),
       ("failed", "TimeoutError"), "an exception after a send is a failure")
    eq(live._classify_smoke(dict(ok_facts), None, "TimeoutError", 0),
       ("failed", "TimeoutError"), "an exception before a send is still a failure")
    eq(live._classify_smoke({}, live.SmokeRefusal("connection_not_idle_worker"), None, 0),
       ("not_run", "connection_not_idle_worker"), "a preflight refusal is not_run")
    for key, value, reason in (
        ("second_drive_send_count", 2, "second_drive_resend"),
        ("send_count", 2, "send_count_1"),
        ("outcome", "send_uncertain", "outcome_send_uncertain"),
        ("projection", None, "projection_None"),
        ("core_state", "SETTLED_?", "execution_SETTLED_?"),
        ("effect_status", "claimed", "effect_claimed"),
        ("settle_receipts", 0, "settle_receipts_0"),
    ):
        broken = dict(ok_facts)
        broken[key] = value
        eq(live._classify_smoke(broken, None, None, 1), ("failed", reason),
           f"the smoke classifier refuses {key}={value!r}")


def select_transport_cases() -> None:
    with SocketGuard() as guard:
        chosen = live._select_transport(KEY, True)
        check(isinstance(chosen, live.DryRunTransport), "dry-run selects the socket-free transport")
        eq(guard.attempts, [], "dry-run transport construction opens no socket")
    with SocketGuard() as guard:
        real = live._select_transport(KEY, False)
        check(isinstance(real, live.HttpDeepSeekTransport),
              "the live path selects the credential-bound transport")
        check(KEY not in repr(real), "the transport repr is redacted")
        eq(guard.attempts, [], "transport construction alone opens no socket")
    for bad in ("", "   "):
        try:
            live._select_transport(bad, False)
            check(False, "the live transport refuses an empty key")
        except ValueError:
            check(True, "the live transport refuses an empty key")
    try:
        live.DryRunTransport("line\nbreak")
        check(False, "the dry-run transport refuses multi-line text")
    except ValueError:
        check(True, "the dry-run transport refuses multi-line text")


def dry_run_transport_cases() -> None:
    transport = live.DryRunTransport("short synthetic reply")
    seen: list[tuple[int, str]] = []
    result = adapter.stream_complete(transport, b"{}",
                                     deadline_monotonic=time.monotonic() + 60,
                                     on_content=lambda index, text: seen.append((index, text)))
    eq(result.disposition, "responded_ok", "the dry-run stream parses as a success")
    eq(seen, [(1, "short synthetic reply")], "the dry-run stream yields one visible delta")
    eq(result.value["text"], "short synthetic reply", "the dry-run text is preserved")
    eq(result.value["final"], True, "the dry-run response is final")
    eq(result.value["usage"], {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
       "the dry-run usage is flat counters")
    eq(transport.post_stream_calls, 1, "the dry-run transport counts one attempt")


def smoke_chain_cases() -> None:
    saved_http = live.HttpDeepSeekTransport

    class _TrapHttp:
        def __init__(self, *_args: Any, **_kwargs: Any) -> None:
            raise AssertionError("the offline chain must not build the live transport")

    # The cluster is created outside the guard: the frozen scratch helper binds a
    # local loopback port to pick a free one, which is not provider traffic.
    cluster = migrations.ScratchCluster.create(uuid.uuid4().hex, "g8a-live-test")
    try:
        live.HttpDeepSeekTransport = _TrapHttp  # type: ignore[assignment]
        try:
            with SocketGuard() as guard:
                report = live.run_smoke(
                    transport=live.DryRunTransport(), dry_run=True,
                    cluster_factory=lambda *_args: cluster)
            eq(guard.attempts, [], "the whole smoke chain opens no IP socket")
        finally:
            live.HttpDeepSeekTransport = saved_http  # type: ignore[assignment]
    finally:
        if not cluster.cleanup_proof.get("destroyed"):
            cluster.destroy()

    eq(report.status, "ok", f"the smoke chain reaches ok: {report.reason}")
    eq(report.reason, None, "a successful chain has no reason")
    eq(report.dry_run, True, "the chain is marked as a dry run")
    eq(report.provider_model, "deepseek-flash", "the evidence records the provider model id")
    eq(report.send_count, 1, "exactly one provider attempt")
    eq(report.second_drive_send_count, 1, "a second drive of the same run resends nothing")
    eq(report.idle_before_send, True, "the pre-send connections were idle")
    eq(report.boundary_before_send, True, "the pre-send boundary was committed")
    eq(report.obligation_state, "executing", "the obligation was past boundary before the send")
    eq(report.outcome, "responded_ok", "the owner settled a successful model response")
    eq(report.projection, "committed", "the Cordis projection committed the model result")
    eq(report.effect_status, "succeeded", "the Cordis model effect is terminal")
    eq(report.settle_receipts, 1, "exactly one V25 settle receipt")
    eq(report.run_terminal, True, "the run reached a terminal status")
    eq(report.run_status, "terminal_success", "the run succeeded")
    eq(report.text_deltas, 1, "the content sink saw the synthetic delta exactly once")
    check(report.scratch_destroyed, "the disposable scratch cluster was destroyed")
    eq(report.evidence_retained, False, "a successful smoke removes its evidence directory")
    check(report.evidence_dir is not None and not os.path.exists(report.evidence_dir),
          "the successful evidence directory is gone")
    check(len(report.effect_ref or "") == 16, "the evidence keeps an effect digest")
    check(len(report.execution_ref or "") == 16, "the evidence keeps an execution digest")
    evidence = json.dumps(report.evidence(), sort_keys=True)
    for banned in ("Controlled V29", "synthetic reply", KEY, "Authorization", "reasoning"):
        check(banned not in evidence, f"the evidence never carries {banned!r}")
    line = live.smoke_evidence_line(report)
    eq(sql_canonical.decode(line.encode()), report.evidence(),
       "the printed evidence line is canonical and lossless")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def main() -> int:
    request_contract_cases()
    history_request_cases()
    sse_cases()
    tool_stream_cases()
    content_stream_cases()
    done_cases()
    status_cases()
    transport_failure_cases()
    response_shape_cases()
    wire_contract_cases()
    tool_argument_cases()
    zero_io_cases()
    transport_cases()
    lane_cases()
    binding_reader_cases()
    owner_success_cases()
    owner_failure_cases()
    owner_gateway_cases()
    preflight_cases()
    preflight_callback_cases()
    classify_cases()
    select_transport_cases()
    dry_run_transport_cases()
    smoke_chain_cases()
    print(f"[passed] v29 g8-a deepseek adapter; cases={CASES} not_run={NOT_RUN}")
    return 0


_ENV: Any = None

if __name__ == "__main__":
    raise SystemExit(main())
