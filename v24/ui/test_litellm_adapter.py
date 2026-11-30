"""No-network checks for the LiteLLM adapter used by the step-5 smoke."""
from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.host.deepseek import AdapterFailure, PreparedCall
from v24.host.litellm_provider import LiteLLMAdapter
from v24.ui import catalog

CHECKS = 0


def check(condition, message="check failed"):
    global CHECKS
    if not condition:
        raise AssertionError(message)
    CHECKS += 1


def equal(actual, expected, message=""):
    if actual != expected:
        raise AssertionError(f"{message}: expected {expected!r}, got {actual!r}")
    check(True)


def _pins():
    rows = []
    for family in catalog.families("litellm-test", "cogcode"):
        for spec in family.tools:
            rows.append({"key": spec.key, "descriptor": catalog._descriptor(spec),
                         "released_at": None})
    return rows


def _effect(cause="start", history=None):
    pins = _pins()
    request = {
        "cause": cause,
        "input": {"messages": [{"role": "user", "content": "go"}],
                  "requires": [{"key": pin["key"]} for pin in pins],
                  "max_output_tokens": 512},
        "reserve": {"tokens": 4096},
        "run_id": str(uuid.uuid4()),
        "budget": {"steps": 8, "tokens": 30000, "wall_ms": 300000,
                   "tool_calls": 4},
    }
    return {"request": request}, pins


def _adapter():
    return LiteLLMAdapter(model="step-5-preview",
                          api_base="https://api.stepfun.com/step_plan/v1",
                          api_key="test-key", timeout_s=30,
                          body_byte_ceiling=catalog.REAL_UI_LIMITS.body_byte_ceiling)


def test_credentials():
    for kwargs in (
        {"model": "", "api_base": "https://x", "api_key": "k"},
        {"model": "step-5-preview", "api_base": "", "api_key": "k"},
        {"model": "step-5-preview", "api_base": "https://x", "api_key": ""},
    ):
        try:
            LiteLLMAdapter(**kwargs)
        except AdapterFailure as exc:
            check(exc.reason in ("model_invalid", "api_base_missing",
                                 "credentials_absent"), exc.reason)
        else:
            raise AssertionError(f"accepted invalid adapter config: {kwargs}")


def test_build_and_history():
    adapter = _adapter()
    effect, pins = _effect()
    prepared = adapter.build(effect, [], pins)
    check(isinstance(prepared, PreparedCall))
    equal(prepared.body["model"], "step-5-preview")
    equal(len(prepared.body["tools"]), 6)
    check(prepared.max_tokens >= 1)
    check(prepared.reserve_tokens == 4096)
    by_key = prepared.tool_map["by_key"]
    check("cogcode_skeleton" in by_key and "cogcode_analyze" in by_key)

    # step-5 does not emit reasoning_content; the continuation must still
    # validate and retain the empty marker instead of fabricating reasoning.
    provider = by_key["cogcode_skeleton"]
    history = [
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "call_1", "type": "function", "name": provider,
             "arguments": "{}"}]},
        {"role": "tool", "tool_call_id": "call_1", "content": "{}"},
    ]
    effect2, _ = _effect("continuation")
    prepared2 = adapter.build(effect2, history, pins)
    assistant = [m for m in prepared2.body["messages"]
                 if m.get("role") == "assistant"][0]
    equal(assistant.get("reasoning_content"), "")
    check(assistant["tool_calls"][0]["function"]["name"] == provider)


def test_interpret_tool_and_final():
    adapter = _adapter()
    effect, pins = _effect()
    prepared = adapter.build(effect, [], pins)
    provider = prepared.tool_map["by_key"]["cogcode_skeleton"]
    tool_body = {
        "id": "resp_1", "model": "step-5-preview",
        "choices": [{"finish_reason": "tool_calls", "message": {
            "role": "assistant", "content": None,
            "tool_calls": [{"id": "call_1", "type": "function",
                            "function": {"name": provider, "arguments": "{}"}}]}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }
    mapped = adapter.interpret(prepared, 200,
                               json.dumps(tool_body).encode(), 42)
    equal(mapped["class"], "success")
    equal(mapped["tool_calls"][0]["key"], "cogcode_skeleton")
    equal(mapped["result"]["usage"]["tokens"], 15)
    equal(mapped["reply"]["provider_metadata"]["provider"], "litellm")

    final_body = {
        "id": "resp_2", "model": "step-5-preview",
        "choices": [{"finish_reason": "stop", "message": {
            "role": "assistant", "content": "done"}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 2},
    }
    final = adapter.interpret(prepared, 200,
                              json.dumps(final_body).encode(), 10)
    equal(final["class"], "success")
    equal(final["result"]["final"]["text"], "done")

    length_body = {
        "id": "resp_3", "model": "step-5-preview",
        "choices": [{"finish_reason": "length", "message": {
            "role": "assistant", "content": None}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 512},
    }
    unknown = adapter.interpret(prepared, 200,
                                json.dumps(length_body).encode(), 10)
    equal(unknown["class"], "unknown")
    equal(unknown["reason"], "finish_length")


def test_send_uses_litellm():
    adapter = _adapter()
    effect, pins = _effect()
    prepared = adapter.build(effect, [], pins)

    class Response:
        def model_dump(self):
            return {"id": "resp_x", "model": "step-5-preview",
                    "choices": [{"finish_reason": "stop", "message": {
                        "role": "assistant", "content": "done"}}],
                    "usage": {"prompt_tokens": 4, "completion_tokens": 2}}

    calls = []
    def completion(**kwargs):
        calls.append(kwargs)
        return Response()

    with patch.object(adapter._litellm, "completion", side_effect=completion):
        status, raw, wall = adapter.send(prepared)
    equal(status, 200)
    check(wall >= 0)
    body = json.loads(raw)
    equal(body["model"], "step-5-preview")
    equal(len(calls), 1)
    equal(calls[0]["model"], "openai/step-5-preview")
    equal(calls[0]["api_base"], "https://api.stepfun.com/step_plan/v1")
    equal(calls[0]["api_key"], "test-key")
    equal(len(calls[0]["tools"]), 6)
    equal(calls[0]["max_tokens"], prepared.max_tokens)
    mapped = adapter.interpret(prepared, status, raw, wall)
    equal(mapped["class"], "success")


def test_no_request_path():
    from v24.ui import litellm_session
    equal(litellm_session.main([]), 0)


def main() -> int:
    cases = [test_credentials, test_build_and_history,
             test_interpret_tool_and_final, test_send_uses_litellm,
             test_no_request_path]
    for fn in cases:
        fn()
    print(f"[passed] v24 LiteLLM adapter; checks={CHECKS}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v24 LiteLLM adapter; {type(exc).__name__}: {exc}",
              file=sys.stderr)
        raise
