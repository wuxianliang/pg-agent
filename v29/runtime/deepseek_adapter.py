"""V29 G8-A DeepSeek Flash streaming adapter (offline shape, owner-invoked).

This module owns the provider wire contract only.  It never opens a socket, never
holds a credential, and never reads an endpoint: the caller injects a
``DeepSeekTransport`` whose concrete implementation lives in the controlled live
entry (``v29.runtime.g8_deepseek_live``).  Public signatures therefore cannot
accept a key, URL or header (G8 plan §D.3); there is no code path here that can
choose a different provider, model or redirect target.

The adapter deliberately does not import ``v24/host/deepseek.py`` and never
settles anything: every real result carries ``settlement="withheld"`` and no
``driver_decision``, so the V25 owner (B3-M) plus the Cordis projection remain
the only writers.

Wire contract (§D.3):

* request: ``model=deepseek-flash``, ``stream=true``,
  ``thinking={"type": "disabled"}``, ``max_tokens=2048``,
  ``stream_options={"include_usage": true}``; input (messages + tools) <= 32 KiB.
* SSE: blank-line framed, incremental UTF-8, ``data:`` payloads only.
* visible text: one ``on_content(index, text)`` call per non-empty
  ``delta.content``; ``reasoning_content`` is dropped.
* tool calls: accumulated by ``index``; id/name may not drift; finish must agree
  with the accumulated calls; ``[DONE]`` must agree with finish.
* tools map to exactly two pinned slots and carry one ``path`` enum value.

Request bytes are encoded in the SQL/Rust canonical domain
(``v29.contracts.sql_canonical``): short control escapes, byte-sorted keys.  That
is the only encoding both the frozen Cordis request boundary and the Rust
``strict_json`` owner gate accept; the contracts-envelope encoder is a different
domain for control-bearing text and must not be used here.
"""
from __future__ import annotations

import codecs
import hashlib
import json
import time
from typing import Any, Callable, Iterable, Iterator, Mapping, Protocol

from v29.contracts import sql_canonical
from v29.runtime.gateway import ExecutionResult

PROVIDER_MODEL = "deepseek-flash"
CONFIG_VERSION = "v29-g8a-deepseek-flash-v1"
MAX_OUTPUT_TOKENS = 2048
#: Input budget for ``messages`` + ``tools`` (the provider request input).
MAX_INPUT_BYTES = 32 * 1024
#: Hard ceiling for the whole canonical request body (input plus fixed fields).
MAX_REQUEST_BYTES = MAX_INPUT_BYTES + 1024
MAX_USER_CHARS = 8 * 1024
MAX_MESSAGE_CHARS = 8 * 1024
MAX_TOOL_CONTENT_CHARS = 4 * 1024
MAX_HISTORY_ENTRIES = 24
MAX_SSE_FRAME_BYTES = 256 * 1024
MAX_SSE_TOTAL_BYTES = 4 * 1024 * 1024
MAX_TOOL_CALLS = 16
MAX_USAGE_FIELDS = 16

PINNED_FIXTURE_PATH = "Sources/Fixture.swift"
TOOL_SLOTS = {
    "repo_read_file": "slot:tools:repo_read_file",
    "repo_get_code_structure": "slot:tools:repo_get_code_structure",
}
SLOT_TOOLS = {slot: name for name, slot in TOOL_SLOTS.items()}
TOOL_ARGUMENT_KEYS = frozenset({"path"})

#: Fixed system contract for the controlled G8-A fixture.  It carries the
#: non-secret configuration version and nothing derived from run state.
SYSTEM_PROMPT = (
    "You are the V29 G8-A controlled integration assistant. "
    "Answer only from the provided context. When a tool is offered, call it at most "
    "once per pinned synthetic file and then answer in the user's language. "
    "Never invent file content or tool output. "
    f"config={CONFIG_VERSION}"
)

TOOL_SCHEMAS: tuple[dict[str, Any], ...] = (
    {
        "type": "function",
        "function": {
            "name": "repo_read_file",
            "description": "Read the pinned synthetic fixture file.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "enum": [PINNED_FIXTURE_PATH]}},
                "required": ["path"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "repo_get_code_structure",
            "description": "Return the code structure of the pinned synthetic fixture file.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "enum": [PINNED_FIXTURE_PATH]}},
                "required": ["path"],
                "additionalProperties": False,
            },
        },
    },
)

AUTH_REJECTED = "provider_auth_rejected"
RATE_LIMITED = "provider_rate_limited"
REQUEST_REJECTED = "provider_request_rejected"
SERVER_ERROR = "provider_server_error"
REDIRECT_REJECTED = "provider_redirect_rejected"
MODEL_MISMATCH = "provider_model_mismatch"
INVALID_RESPONSE = "invalid_provider_response"
INVALID_TOOL_ARGUMENTS = "invalid_tool_arguments"


class DeepSeekAdapterError(Exception):
    """Base class for adapter refusals raised before a provider result exists."""


class RequestShapeError(DeepSeekAdapterError):
    """The injected dispatch cannot be turned into a well-formed request."""


class SseProtocolError(DeepSeekAdapterError):
    """The SSE byte stream is malformed/truncated; the response is not trustworthy."""


class NotSentError(DeepSeekAdapterError):
    """Raised by a transport that can prove no request byte reached the provider."""


class ProviderStreamError(DeepSeekAdapterError):
    """Raised by a transport after a request may have been sent."""


class StreamResponse(Protocol):
    """Minimal response surface a transport must expose."""

    status_code: int

    def iter_bytes(self) -> Iterator[bytes]: ...


class DeepSeekTransport(Protocol):
    """Credential-bound transport.  The entry point owns URL, headers and key."""

    def post_stream(self, *, body: bytes, deadline_monotonic: float) -> Any: ...


# ---------------------------------------------------------------------------
# request construction
# ---------------------------------------------------------------------------


def build_request(dispatch: Any, *, tools_enabled: bool) -> bytes:
    """Build the exact canonical Chat Completions request body.

    ``dispatch`` is a Cordis model effect (``GatewayDispatch`` or ``DriverStep``).
    The visible prompt comes from the committed run input plus committed history;
    it is never taken from model arguments, and the effect identifiers are never
    copied into the provider request.
    """
    try:
        return _build_request(dispatch, tools_enabled=tools_enabled)
    except sql_canonical.SqlCanonicalError:
        # A float/duplicate-key/non-UTF-8 run input is outside the canonical domain;
        # it is a pre-send shape refusal, never a partial request.
        raise RequestShapeError("request_not_encodable") from None


def _build_request(dispatch: Any, *, tools_enabled: bool) -> bytes:
    if type(tools_enabled) is not bool:
        raise RequestShapeError("tools_enabled must be bool")
    if getattr(dispatch, "kind", None) != "model_call":
        raise RequestShapeError("dispatch_kind")
    context = getattr(dispatch, "context", None)
    if not isinstance(context, Mapping):
        context = {}
    user_text = _run_input_text(context.get("run_input"))
    history = _history_messages(context.get("history"))
    tools = list(TOOL_SCHEMAS) if tools_enabled else None

    messages = _fit_messages(user_text, history, tools)
    body: dict[str, Any] = {
        "messages": messages,
        "model": PROVIDER_MODEL,
        "max_tokens": MAX_OUTPUT_TOKENS,
        "stream": True,
        "stream_options": {"include_usage": True},
        "thinking": {"type": "disabled"},
    }
    if tools is not None:
        body["tools"] = tools
    encoded = sql_canonical.encode(body)
    if len(encoded) > MAX_REQUEST_BYTES:
        raise RequestShapeError("request_too_large")
    return encoded


def _run_input_text(run_input: Any) -> str:
    if not isinstance(run_input, Mapping) or not run_input:
        raise RequestShapeError("run_input_absent")
    text = run_input.get("text")
    if isinstance(text, str) and text.strip():
        return text
    if isinstance(text, str):
        raise RequestShapeError("run_input_text_empty")
    # A structured run input is forwarded as canonical JSON, never as Python repr.
    return sql_canonical.encode(dict(run_input)).decode("utf-8")


def _history_messages(history: Any) -> list[dict[str, Any]]:
    if isinstance(history, (str, bytes)) or not isinstance(history, Iterable):
        return []
    entries = [entry for entry in history if isinstance(entry, Mapping)]
    messages: list[dict[str, Any]] = []
    pending: set[str] = set()
    for entry in entries[-MAX_HISTORY_ENTRIES:]:
        kind = entry.get("kind")
        if kind == "model_call":
            assistant, call_ids = _assistant_message(entry)
            if assistant is None:
                continue
            messages.append(assistant)
            pending = call_ids
        elif kind == "tool_call":
            message = _tool_message(entry, pending)
            if message is None:
                continue
            messages.append(message)
            pending.discard(str(message["tool_call_id"]))
    return messages


def _assistant_message(entry: Mapping[str, Any]) -> tuple[dict[str, Any] | None, set[str]]:
    outcome = entry.get("outcome")
    body = outcome.get("body") if isinstance(outcome, Mapping) else None
    if not isinstance(body, Mapping) or body.get("kind") != "model_call":
        return None, set()
    result = body.get("result")
    if not isinstance(result, Mapping):
        return None, set()
    text = result.get("text") if isinstance(result.get("text"), str) else ""
    message: dict[str, Any] = {"role": "assistant", "content": _clip(text, MAX_MESSAGE_CHARS)}
    calls: list[dict[str, Any]] = []
    call_ids: set[str] = set()
    raw_calls = result.get("tool_calls")
    if isinstance(raw_calls, list):
        for call in raw_calls[:MAX_TOOL_CALLS]:
            if not isinstance(call, Mapping):
                continue
            call_id = call.get("call_id")
            key = call.get("key")
            args = call.get("args")
            name = SLOT_TOOLS.get(key) if isinstance(key, str) else None
            if not isinstance(call_id, str) or not call_id or name is None:
                continue
            if not isinstance(args, Mapping) or set(args) != TOOL_ARGUMENT_KEYS:
                continue
            calls.append({
                "id": call_id,
                "type": "function",
                "function": {"name": name, "arguments": sql_canonical.encode(dict(args)).decode("utf-8")},
            })
            call_ids.add(call_id)
    if calls:
        message["tool_calls"] = calls
    if not calls and not message["content"]:
        return None, set()
    return message, call_ids


def _tool_message(entry: Mapping[str, Any], pending: set[str]) -> dict[str, Any] | None:
    effect_input = entry.get("input")
    call_id = effect_input.get("call_id") if isinstance(effect_input, Mapping) else None
    key = effect_input.get("key") if isinstance(effect_input, Mapping) else None
    if not isinstance(call_id, str) or call_id not in pending:
        return None
    summary = _tool_result_summary(entry.get("outcome"), key)
    return {
        "role": "tool",
        "tool_call_id": call_id,
        "content": sql_canonical.encode(summary).decode("utf-8"),
    }


def _tool_result_summary(outcome: Any, key: Any) -> dict[str, Any]:
    """Filter a committed tool result down to a re-identifiable summary.

    Only the pinned tool slot, the status, a content digest and a bounded text
    excerpt may ever leave the process; raw outputs, paths and evidence are not
    forwarded.
    """
    summary: dict[str, Any] = {"tool": key if isinstance(key, str) else None}
    body = outcome.get("body") if isinstance(outcome, Mapping) else None
    result = body.get("result") if isinstance(body, Mapping) else None
    if not isinstance(result, Mapping):
        summary["status"] = "unavailable"
        return summary
    status = result.get("status")
    summary["status"] = status if isinstance(status, str) else "unknown"
    output = result.get("output")
    if not isinstance(output, Mapping):
        return summary
    if summary["status"] == "error":
        error = output.get("error")
        code = error.get("code") if isinstance(error, Mapping) else None
        summary["code"] = code if isinstance(code, str) else "tool_error"
        return summary
    text = output.get("content")
    if not isinstance(text, str):
        text = output.get("structure")
    if isinstance(text, str):
        summary["text"] = _clip(text, MAX_TOOL_CONTENT_CHARS)
        summary["chars"] = len(text)
        summary["sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    else:
        summary["output_sha256"] = hashlib.sha256(sql_canonical.encode(dict(output))).hexdigest()
    return summary


def _fit_messages(user_text: str, history: list[dict[str, Any]], tools: Any) -> list[dict[str, Any]]:
    system = {"role": "system", "content": SYSTEM_PROMPT}
    user = {"role": "user", "content": _clip(user_text, MAX_USER_CHARS)}
    messages = [system, user, *history]
    if _input_size(messages, tools) <= MAX_INPUT_BYTES:
        return messages
    # History is all-or-nothing: dropping only part of a round would leave an
    # assistant tool call without its paired tool message.
    messages = [system, user]
    if _input_size(messages, tools) <= MAX_INPUT_BYTES:
        return messages
    low, high = 0, len(user["content"])
    while low < high:
        middle = (low + high + 1) // 2
        candidate = [system, {"role": "user", "content": user["content"][:middle]}]
        if _input_size(candidate, tools) <= MAX_INPUT_BYTES:
            low = middle
        else:
            high = middle - 1
    messages = [system, {"role": "user", "content": user["content"][:low]}]
    if _input_size(messages, tools) > MAX_INPUT_BYTES:
        raise RequestShapeError("input_too_large")
    return messages


def _input_size(messages: list[Any], tools: Any) -> int:
    return len(sql_canonical.encode({"messages": messages, "tools": list(tools) if tools else []}))


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit]


# ---------------------------------------------------------------------------
# SSE framing
# ---------------------------------------------------------------------------


def iter_sse_data(chunks: Iterable[bytes]) -> Iterator[str]:
    """Yield ``data`` payloads from a blank-line framed SSE byte stream.

    The decoder is incremental, so a multi-byte character may span chunks.  A
    malformed line, an oversized frame/stream, or an invalid UTF-8 sequence
    raises ``SseProtocolError``; a trailing unterminated frame is discarded per
    the SSE specification (the caller treats the missing ``[DONE]`` as unknown).
    """
    decoder = codecs.getincrementaldecoder("utf-8")("strict")
    reader = _SseFrameReader()
    total = 0
    for chunk in chunks:
        if isinstance(chunk, memoryview):
            chunk = chunk.tobytes()
        if not isinstance(chunk, (bytes, bytearray)):
            raise SseProtocolError("chunk_type")
        raw = bytes(chunk)
        total += len(raw)
        if total > MAX_SSE_TOTAL_BYTES:
            raise SseProtocolError("stream_too_large")
        try:
            text = decoder.decode(raw)
        except UnicodeDecodeError:
            raise SseProtocolError("invalid_utf8") from None
        for payload in reader.feed(text):
            yield payload
    try:
        decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        # A cut multi-byte tail is indistinguishable from a truncated stream.
        raise SseProtocolError("invalid_utf8_tail") from None


class _SseLineBuffer:
    """Split text into complete lines for CRLF, LF and lone CR terminators."""

    def __init__(self) -> None:
        self._line: list[str] = []
        self._after_cr = False

    def feed(self, text: str) -> list[str]:
        lines: list[str] = []
        for char in text:
            if self._after_cr:
                self._after_cr = False
                if char == "\n":
                    continue  # the CR of a CRLF pair already ended the line
            if char == "\n":
                lines.append("".join(self._line))
                self._line = []
            elif char == "\r":
                lines.append("".join(self._line))
                self._line = []
                self._after_cr = True
            else:
                self._line.append(char)
        return lines


class _SseFrameReader:
    """Accumulate complete SSE events; a blank line dispatches one frame."""

    def __init__(self) -> None:
        self._lines = _SseLineBuffer()
        self._data: list[str] = []
        self._size = 0

    def feed(self, text: str) -> Iterator[str]:
        for line in self._lines.feed(text):
            if line == "":
                if self._data:
                    payload = "\n".join(self._data)
                    self._data = []
                    self._size = 0
                    yield payload
                else:
                    self._size = 0
                continue
            if "\x00" in line:
                raise SseProtocolError("nul_in_frame")
            if line.startswith(":"):
                continue
            field, separator, value = line.partition(":")
            if not separator:
                raise SseProtocolError("malformed_line")
            if value.startswith(" "):
                value = value[1:]
            if field != "data":
                continue
            self._size += len(value)
            if self._size > MAX_SSE_FRAME_BYTES:
                raise SseProtocolError("frame_too_large")
            self._data.append(value)


# ---------------------------------------------------------------------------
# streaming completion
# ---------------------------------------------------------------------------


def stream_complete(transport: DeepSeekTransport, request: bytes, *,
                    deadline_monotonic: float,
                    on_content: Callable[[int, str], None]) -> ExecutionResult:
    """Consume one streamed completion into an ``ExecutionResult``.

    The returned result is always ``settlement="withheld"`` and never carries a
    ``driver_decision``: only the V25 owner may settle the attempt.
    """
    if not isinstance(request, (bytes, bytearray)) or not request:
        raise ValueError("request must be non-empty bytes")
    if type(deadline_monotonic) not in (int, float) or deadline_monotonic != deadline_monotonic:
        raise ValueError("deadline_monotonic must be a finite number")
    if not callable(on_content):
        raise ValueError("on_content must be callable")
    clock = time.monotonic
    started = clock()
    deadline = float(deadline_monotonic)
    if clock() >= deadline:
        return _known_not_sent(started)
    entered = False
    try:
        manager = transport.post_stream(body=bytes(request), deadline_monotonic=deadline)
        with manager as response:
            entered = True
            return _consume(response, clock=clock, started=started, deadline=deadline,
                            on_content=on_content, transport=transport)
    except NotSentError:
        if not entered:
            return _known_not_sent(started)
        return _uncertain(started, "transport_not_sent_after_enter")
    except ProviderStreamError as exc:
        return _uncertain(started, _reason_of(exc, "stream_error"))
    except SseProtocolError as exc:
        return _uncertain(started, _reason_of(exc, "sse_protocol"))
    except TimeoutError:
        return _uncertain(started, "timeout")
    except Exception as exc:  # noqa: BLE001 - the provider boundary stays conservative
        return _uncertain(started, "transport_exception:" + type(exc).__name__)


def _consume(response: Any, *, clock: Callable[[], float], started: float,
             deadline: float, on_content: Callable[[int, str], None],
             transport: Any | None = None) -> ExecutionResult:
    status = getattr(response, "status_code", None)
    if type(status) is not int:
        raise ProviderStreamError("missing_status")
    if status != 200:
        return _typed_error(started, _status_error_code(status), status)
    assembly = _StreamAssembly(on_content, transport)
    try:
        chunks = _deadline_guarded(response, clock=clock, deadline=deadline)
        done = False
        for payload in iter_sse_data(chunks):
            if payload == "[DONE]":
                done = True
                break
            assembly.apply(_parse_event(payload))
        if not done:
            return _uncertain(started, "missing_done")
        return assembly.finish(started)
    except _ResponseRejected as rejected:
        return _typed_error(started, rejected.code, status, rejected.reason)
    except SseProtocolError as exc:
        return _uncertain(started, _reason_of(exc, "sse_protocol"))
    except _DeadlineExceeded:
        return _uncertain(started, "timeout")
    except (NotSentError, ProviderStreamError) as exc:
        return _uncertain(started, _reason_of(exc, "stream_error"))
    except TimeoutError:
        return _uncertain(started, "timeout")
    except Exception as exc:  # noqa: BLE001 - a broken stream is never a success
        return _uncertain(started, "stream_exception:" + type(exc).__name__)


class _DeadlineExceeded(Exception):
    pass


def _deadline_guarded(response: Any, *, clock: Callable[[], float],
                      deadline: float) -> Iterator[bytes]:
    iterate = getattr(response, "iter_bytes", None)
    if not callable(iterate):
        raise ProviderStreamError("missing_iter_bytes")
    for chunk in iterate():
        if clock() >= deadline:
            raise _DeadlineExceeded()
        yield chunk
        if clock() >= deadline:
            raise _DeadlineExceeded()


def _parse_event(payload: str) -> Mapping[str, Any]:
    try:
        event = json.loads(payload, object_pairs_hook=_unique_object,
                           parse_float=_reject_float, parse_constant=_reject_constant)
    except _ResponseRejected:
        raise
    except Exception:
        raise _ResponseRejected(INVALID_RESPONSE, "malformed_json") from None
    if not isinstance(event, Mapping):
        raise _ResponseRejected(INVALID_RESPONSE, "event_not_object")
    return event


class _ResponseRejected(Exception):
    def __init__(self, code: str, reason: str) -> None:
        super().__init__(code + ":" + reason)
        self.code = code
        self.reason = reason


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _ResponseRejected(INVALID_RESPONSE, "duplicate_json_key")
        result[key] = value
    return result


def _reject_float(_value: str) -> Any:
    raise _ResponseRejected(INVALID_RESPONSE, "float_not_allowed")


def _reject_constant(_value: str) -> Any:
    raise _ResponseRejected(INVALID_RESPONSE, "constant_not_allowed")


class _StreamAssembly:
    """Accumulate one streamed completion under the frozen §D.3 rules."""

    def __init__(self, on_content: Callable[[int, str], None],
                 transport: Any | None = None) -> None:
        self._on_content = on_content
        self._transport = transport
        self._model_seen = False
        self._text: list[str] = []
        self._calls: dict[int, dict[str, Any]] = {}
        self._finish: str | None = None
        self._usage: Mapping[str, Any] | None = None
        self._usage_seen = False
        self._delta_index = 0

    def apply(self, event: Mapping[str, Any]) -> None:
        model = event.get("model")
        if model is not None or not self._model_seen:
            if model != PROVIDER_MODEL:
                raise _ResponseRejected(MODEL_MISMATCH, "model_id")
            self._model_seen = True
            if self._transport is not None:
                # Observability only: the joint evidence records the provider's
                # own response model; the exact-match check above is the gate.
                setattr(self._transport, "last_provider_model", model)
        usage = event.get("usage")
        if usage is not None:
            self._record_usage(usage)
        choices = event.get("choices")
        if choices is None:
            if usage is None:
                raise _ResponseRejected(INVALID_RESPONSE, "missing_choices")
            return
        if not isinstance(choices, list):
            raise _ResponseRejected(INVALID_RESPONSE, "choices_not_list")
        if len(choices) > 1:
            raise _ResponseRejected(INVALID_RESPONSE, "multiple_choices")
        for choice in choices:
            if not isinstance(choice, Mapping):
                raise _ResponseRejected(INVALID_RESPONSE, "choice_not_object")
            index = choice.get("index", 0)
            if type(index) is not int or index != 0:
                raise _ResponseRejected(INVALID_RESPONSE, "choice_index")
            delta = choice.get("delta")
            if delta is not None:
                if not isinstance(delta, Mapping):
                    raise _ResponseRejected(INVALID_RESPONSE, "delta_not_object")
                self._apply_delta(delta)
            finish = choice.get("finish_reason")
            if finish is not None:
                if not isinstance(finish, str) or not finish:
                    raise _ResponseRejected(INVALID_RESPONSE, "finish_type")
                if self._finish is not None:
                    raise _ResponseRejected(INVALID_RESPONSE, "multiple_finish")
                self._finish = finish

    def _apply_delta(self, delta: Mapping[str, Any]) -> None:
        role = delta.get("role")
        if role is not None and role != "assistant":
            raise _ResponseRejected(INVALID_RESPONSE, "delta_role")
        reasoning = delta.get("reasoning_content")
        if reasoning is not None and not isinstance(reasoning, str):
            raise _ResponseRejected(INVALID_RESPONSE, "reasoning_type")
        content = delta.get("content")
        if content is not None:
            if not isinstance(content, str):
                raise _ResponseRejected(INVALID_RESPONSE, "content_type")
            if content:
                self._delta_index += 1
                self._on_content(self._delta_index, content)
                self._text.append(content)
        calls = delta.get("tool_calls")
        if calls is not None:
            if not isinstance(calls, list):
                raise _ResponseRejected(INVALID_RESPONSE, "tool_calls_type")
            for call in calls:
                self._apply_tool_delta(call)

    def _apply_tool_delta(self, call: Any) -> None:
        if not isinstance(call, Mapping):
            raise _ResponseRejected(INVALID_RESPONSE, "tool_call_not_object")
        index = call.get("index")
        if type(index) is not int or index < 0 or index >= MAX_TOOL_CALLS:
            raise _ResponseRejected(INVALID_RESPONSE, "tool_call_index")
        recorded = self._calls.setdefault(index, {"call_id": None, "name": None, "arguments": ""})
        call_id = call.get("id")
        if call_id is not None:
            if not isinstance(call_id, str) or not call_id or len(call_id) > 128:
                raise _ResponseRejected(INVALID_RESPONSE, "tool_call_id_type")
            if recorded["call_id"] not in (None, call_id):
                raise _ResponseRejected(INVALID_RESPONSE, "tool_call_id_drift")
            recorded["call_id"] = call_id
        kind = call.get("type")
        if kind is not None and kind != "function":
            raise _ResponseRejected(INVALID_RESPONSE, "tool_call_type")
        function = call.get("function")
        if function is None:
            return
        if not isinstance(function, Mapping):
            raise _ResponseRejected(INVALID_RESPONSE, "tool_function_not_object")
        name = function.get("name")
        if name is not None:
            if not isinstance(name, str) or not name:
                raise _ResponseRejected(INVALID_RESPONSE, "tool_name_type")
            if recorded["name"] not in (None, name):
                raise _ResponseRejected(INVALID_RESPONSE, "tool_name_drift")
            recorded["name"] = name
        arguments = function.get("arguments")
        if arguments is not None:
            if not isinstance(arguments, str):
                raise _ResponseRejected(INVALID_RESPONSE, "tool_arguments_type")
            recorded["arguments"] += arguments
            if len(recorded["arguments"]) > MAX_INPUT_BYTES:
                raise _ResponseRejected(INVALID_TOOL_ARGUMENTS, "tool_arguments_too_large")

    def _record_usage(self, usage: Any) -> None:
        """Validate the token accounting and flatten it to non-negative counters.

        OpenAI-compatible usage may carry nested ``*_tokens_details`` objects.  The
        frozen G2 model result only accepts flat counters, so nested details are
        validated and then dropped: they are informational, not authority.
        """
        if self._usage_seen:
            raise _ResponseRejected(INVALID_RESPONSE, "multiple_usage")
        if not isinstance(usage, Mapping) or not usage or len(usage) > MAX_USAGE_FIELDS:
            raise _ResponseRejected(INVALID_RESPONSE, "usage_shape")
        normalized: dict[str, int] = {}
        for key, value in usage.items():
            if not isinstance(key, str) or not key:
                raise _ResponseRejected(INVALID_RESPONSE, "usage_key")
            if isinstance(value, Mapping):
                self._check_usage_detail(value)
                continue
            if type(value) is not int or value < 0:
                raise _ResponseRejected(INVALID_RESPONSE, "usage_value")
            normalized[key] = value
        if not normalized:
            raise _ResponseRejected(INVALID_RESPONSE, "usage_empty")
        self._usage_seen = True
        self._usage = normalized

    @staticmethod
    def _check_usage_detail(detail: Mapping[str, Any]) -> None:
        if not detail or len(detail) > MAX_USAGE_FIELDS:
            raise _ResponseRejected(INVALID_RESPONSE, "usage_detail_shape")
        for key, value in detail.items():
            if not isinstance(key, str) or not key:
                raise _ResponseRejected(INVALID_RESPONSE, "usage_detail_key")
            if type(value) is not int or value < 0:
                raise _ResponseRejected(INVALID_RESPONSE, "usage_detail_value")

    def finish(self, started: float) -> ExecutionResult:
        if self._finish is None:
            raise _ResponseRejected(INVALID_RESPONSE, "finish_absent")
        if self._finish == "stop":
            if self._calls:
                raise _ResponseRejected(INVALID_RESPONSE, "stop_with_tool_calls")
        elif self._finish == "tool_calls":
            if not self._calls:
                raise _ResponseRejected(INVALID_RESPONSE, "tool_calls_without_calls")
        elif self._finish == "length":
            raise _ResponseRejected(INVALID_RESPONSE, "finish_length")
        else:
            raise _ResponseRejected(INVALID_RESPONSE, "finish_unknown")
        if not self._usage_seen:
            raise _ResponseRejected(INVALID_RESPONSE, "usage_absent")
        tool_calls = _normalize_tool_calls(self._calls)
        text = "".join(self._text)
        value = {
            "text": text,
            "tool_calls": tool_calls,
            "interaction": None,
            "final": self._finish == "stop",
            "usage": dict(self._usage) if self._usage is not None else None,
        }
        return ExecutionResult(
            "responded_ok", value=value, cleanup="complete",
            wall_ms=_elapsed_ms(started), settlement="withheld",
        )


def _normalize_tool_calls(calls: Mapping[int, Mapping[str, Any]]) -> list[dict[str, Any]]:
    indexes = sorted(calls)
    if indexes != list(range(len(indexes))):
        raise _ResponseRejected(INVALID_TOOL_ARGUMENTS, "tool_index_gap")
    normalized: list[dict[str, Any]] = []
    slots: list[str] = []
    call_ids: list[str] = []
    for index in indexes:
        recorded = calls[index]
        call_id = recorded.get("call_id")
        if not isinstance(call_id, str) or not call_id:
            raise _ResponseRejected(INVALID_TOOL_ARGUMENTS, "tool_call_id_absent")
        name = recorded.get("name")
        slot = TOOL_SLOTS.get(name) if isinstance(name, str) else None
        if slot is None:
            raise _ResponseRejected(INVALID_TOOL_ARGUMENTS, "unknown_tool")
        args = _parse_tool_arguments(recorded.get("arguments"))
        normalized.append({"call_id": call_id, "key": slot, "args": args})
        slots.append(slot)
        call_ids.append(call_id)
    if len(set(slots)) != len(slots):
        # Two different ids for one pinned slot are refused; the slot is never rewritten.
        raise _ResponseRejected(INVALID_TOOL_ARGUMENTS, "duplicate_slot")
    if len(set(call_ids)) != len(call_ids):
        raise _ResponseRejected(INVALID_TOOL_ARGUMENTS, "duplicate_call_id")
    return normalized


def _parse_tool_arguments(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, str) or not raw:
        raise _ResponseRejected(INVALID_TOOL_ARGUMENTS, "arguments_absent")
    try:
        args = json.loads(raw, object_pairs_hook=_unique_tool_object,
                          parse_float=_reject_tool_float, parse_constant=_reject_tool_constant)
    except _ResponseRejected:
        raise
    except Exception:
        raise _ResponseRejected(INVALID_TOOL_ARGUMENTS, "arguments_not_json") from None
    if not isinstance(args, dict):
        raise _ResponseRejected(INVALID_TOOL_ARGUMENTS, "arguments_not_object")
    unknown = set(args) - TOOL_ARGUMENT_KEYS
    if unknown:
        raise _ResponseRejected(INVALID_TOOL_ARGUMENTS, "unknown_argument")
    if "path" not in args:
        raise _ResponseRejected(INVALID_TOOL_ARGUMENTS, "path_absent")
    if args["path"] != PINNED_FIXTURE_PATH:
        raise _ResponseRejected(INVALID_TOOL_ARGUMENTS, "path_out_of_pinned_enum")
    return dict(args)


def _unique_tool_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _ResponseRejected(INVALID_TOOL_ARGUMENTS, "duplicate_argument_key")
        result[key] = value
    return result


def _reject_tool_float(_value: str) -> Any:
    raise _ResponseRejected(INVALID_TOOL_ARGUMENTS, "arguments_float")


def _reject_tool_constant(_value: str) -> Any:
    raise _ResponseRejected(INVALID_TOOL_ARGUMENTS, "arguments_constant")


# ---------------------------------------------------------------------------
# result helpers
# ---------------------------------------------------------------------------


def _elapsed_ms(started: float) -> int:
    elapsed = int((time.monotonic() - started) * 1000)
    return elapsed if elapsed >= 0 else 0


def _known_not_sent(started: float) -> ExecutionResult:
    # A known-not-sent result carries no error/value (the frozen gateway shape).
    return ExecutionResult("known_not_sent", value=None, error=None, cleanup="complete",
                           wall_ms=_elapsed_ms(started), settlement="withheld")


def _uncertain(started: float, reason: str) -> ExecutionResult:
    return ExecutionResult("send_uncertain", cleanup="unknown",
                           residual_debt={"reason": reason},
                           wall_ms=_elapsed_ms(started), settlement="withheld")


def _typed_error(started: float, code: str, status: int | None = None,
                 reason: str | None = None) -> ExecutionResult:
    error: dict[str, Any] = {"code": code}
    detail: dict[str, Any] = {}
    if status is not None:
        detail["status"] = int(status)
    if reason is not None:
        detail["reason"] = reason
    if detail:
        error["detail"] = detail
    return ExecutionResult("responded_error", value=None, error=error, cleanup="complete",
                           wall_ms=_elapsed_ms(started), settlement="withheld")


def _status_error_code(status: int) -> str:
    if 300 <= status < 400:
        return REDIRECT_REJECTED
    if status in (401, 403):
        return AUTH_REJECTED
    if status == 429:
        return RATE_LIMITED
    if 400 <= status < 500:
        return REQUEST_REJECTED
    if 500 <= status < 600:
        return SERVER_ERROR
    return INVALID_RESPONSE


def _reason_of(exc: BaseException, fallback: str) -> str:
    text = str(exc).strip()
    return text[:128] if text else fallback


__all__ = [
    "PROVIDER_MODEL", "CONFIG_VERSION", "MAX_OUTPUT_TOKENS", "MAX_INPUT_BYTES",
    "PINNED_FIXTURE_PATH", "TOOL_SLOTS", "TOOL_SCHEMAS", "SYSTEM_PROMPT",
    "AUTH_REJECTED", "RATE_LIMITED", "REQUEST_REJECTED", "SERVER_ERROR",
    "REDIRECT_REJECTED", "MODEL_MISMATCH", "INVALID_RESPONSE", "INVALID_TOOL_ARGUMENTS",
    "DeepSeekAdapterError", "RequestShapeError", "SseProtocolError",
    "NotSentError", "ProviderStreamError", "StreamResponse", "DeepSeekTransport",
    "build_request", "iter_sse_data", "stream_complete",
]
