"""LiteLLM-backed provider adapter for the real V24 smoke path.

This adapter reuses the DeepSeek adapter's request construction, tool-name
mapping, lease policy and v24 outcome shapes, but sends the prepared
OpenAI-compatible body through ``litellm.completion``.  It is intentionally
separate from ``DeepSeekAdapter`` so the pinned DeepSeek contract (model name,
official endpoint, pricing) stays untouched.

Credentials are read from the caller-supplied arguments only; they are never
printed, journaled or placed in the request metadata.
"""
from __future__ import annotations

import dataclasses
import json
import time

from v15.provider.errors import ProviderRejected, ProviderUncertain, detail

from .deepseek import (
    MODEL, AdapterFailure, DeepSeekAdapter, PreparedCall, ProviderReply,
    _ID_RE, _MAX_TOOL_CALLS, _usage_from_message,
)

__all__ = ["LiteLLMAdapter"]


class LiteLLMAdapter(DeepSeekAdapter):
    """OpenAI-compatible completion through LiteLLM (e.g. step-5-preview)."""

    def __init__(self, *, model: str, api_base: str, api_key: str,
                 timeout_s: float = 120.0, body_byte_ceiling: int | None = None):
        if not isinstance(model, str) or not model:
            raise AdapterFailure("model_invalid")
        if not isinstance(api_base, str) or not api_base:
            raise AdapterFailure("api_base_missing")
        if not isinstance(api_key, str) or not api_key:
            raise AdapterFailure("credentials_absent")
        super().__init__(api_key="litellm", timeout_s=timeout_s,
                         body_byte_ceiling=body_byte_ceiling)
        self.model = model
        self._api_base = api_base
        self._api_key = api_key
        try:
            import litellm
        except ImportError:
            raise AdapterFailure("litellm_absent") from None
        litellm.suppress_debug_info = True
        litellm.set_verbose = False
        self._litellm = litellm

    def __repr__(self) -> str:
        return (f"LiteLLMAdapter(model={self.model!r}, "
                f"timeout_s={self.timeout_s!r}, configured=True)")

    def _messages(self, request: dict, cause: str, history: list[dict]):
        messages, seed, appended = super()._messages(request, cause, history)
        if cause not in ("start", "spawn"):
            # step-5-preview does not emit DeepSeek-style reasoning_content.
            # The v24 history validator requires a string on assistant tool
            # turns; an empty string preserves the wire shape without
            # fabricating model reasoning.
            normalized = []
            for item in messages:
                item = dict(item)
                if (item.get("role") == "assistant" and item.get("tool_calls")
                        and not isinstance(item.get("reasoning_content"), str)):
                    item["reasoning_content"] = ""
                normalized.append(item)
            messages = normalized
        return messages, seed, appended

    def build(self, effect: dict, history: list[dict],
              pins: list[dict]) -> PreparedCall:
        prepared = super().build(effect, history, pins)
        body = dict(prepared.body)
        body["model"] = self.model
        return dataclasses.replace(prepared, body=body)

    def send(self, prepared: PreparedCall):
        import litellm
        started = time.monotonic()
        kwargs = {
            "model": f"openai/{self.model}",
            "api_base": self._api_base,
            "api_key": self._api_key,
            "messages": prepared.body["messages"],
            "max_tokens": prepared.body.get("max_tokens"),
            "stream": False,
            "timeout": self.timeout_s,
        }
        if isinstance(prepared.body.get("tools"), list):
            kwargs["tools"] = prepared.body["tools"]
        try:
            response = litellm.completion(**kwargs)
        except litellm.exceptions.RateLimitError as exc:
            return _exception_status(exc, 429), b"", _wall(started)
        except litellm.exceptions.Timeout as exc:
            raise ProviderUncertain(detail("timeout")) from exc
        except litellm.exceptions.APIConnectionError as exc:
            raise ProviderUncertain(detail("transport")) from exc
        except litellm.exceptions.BadRequestError as exc:
            return _exception_status(exc, 400), b"", _wall(started)
        except litellm.exceptions.AuthenticationError as exc:
            raise ProviderRejected(detail("authentication", 401)) from exc
        except Exception as exc:  # noqa: BLE001 - transport boundary
            raise ProviderUncertain(detail("transport")) from exc
        wall_ms = _wall(started)
        data = response.model_dump()
        return 200, json.dumps(data, ensure_ascii=False,
                               separators=(",", ":")).encode("utf-8"), wall_ms

    def interpret(self, prepared: PreparedCall, status: int, raw: bytes,
                  wall_ms: int) -> dict:
        if status != 200:
            return super().interpret(prepared, status, raw, wall_ms)
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return self._unknown("response_not_json", wall_ms)
        if not isinstance(body, dict):
            return self._unknown("response_not_object", wall_ms)
        if body.get("model") not in (self.model, None):
            return self._unknown("model_mismatch", wall_ms)
        choices = body.get("choices")
        if not isinstance(choices, list) or len(choices) != 1 or not isinstance(
                choices[0], dict):
            return self._unknown("choices_invalid", wall_ms)
        choice = choices[0]
        finish = choice.get("finish_reason")
        message = choice.get("message")
        if not isinstance(message, dict):
            return self._unknown("message_invalid", wall_ms)
        usage = body.get("usage")
        prompt, completion = _usage_from_message(usage)
        if not isinstance(usage, dict) or prompt is None or completion is None:
            return self._unknown("usage_invalid", wall_ms)
        tokens = prompt + completion
        content = message.get("content")
        reasoning = message.get("reasoning_content")
        if reasoning is not None and not isinstance(reasoning, str):
            return self._unknown("reasoning_invalid", wall_ms, tokens)
        response_id = body.get("id") if isinstance(body.get("id"), str) else None
        if response_id is not None and not _ID_RE.fullmatch(response_id):
            response_id = None
        metadata = {
            "finish_reason": finish if isinstance(finish, str) else None,
            "model": body.get("model") if isinstance(body.get("model"), str)
            else self.model,
            "provider": "litellm",
            "response_id": response_id,
        }
        reply = ProviderReply(
            finish_kind=finish if isinstance(finish, str) else "unknown",
            content=content if isinstance(content, str) else None,
            tool_calls=None,
            prompt_tokens=prompt,
            completion_tokens=completion,
            wall_ms=wall_ms,
            reasoning_content=reasoning,
            response_id=response_id,
            provider_metadata=metadata,
        )
        if finish == "content_filter":
            return self._failure("content_filter", tokens, wall_ms, reply)
        if finish == "tool_calls":
            return self._tool_calls(prepared, message, content, reply, tokens,
                                    wall_ms)
        if finish == "stop":
            calls = message.get("tool_calls")
            if calls is not None and not isinstance(calls, list):
                return self._unknown("contradictory_finish", wall_ms, tokens, reply)
            if isinstance(calls, list) and calls:
                return self._unknown("contradictory_finish", wall_ms, tokens, reply)
            if not isinstance(content, str):
                return self._unknown("content_missing", wall_ms, tokens, reply)
            result = {"final": {"text": content},
                      "usage": {"tokens": tokens, "wall_ms": wall_ms}}
            assistant = {"role": "assistant", "content": content}
            if reasoning is not None:
                assistant["reasoning_content"] = reasoning
            return {"class": "success", "result": result,
                    "reply": reply.to_dict(), "assistant_message": assistant,
                    "tool_calls": None, "reason": None}
        if finish in ("length", "aborted", "insufficient_system_resource",
                      "other", None):
            return self._unknown(f"finish_{finish}", wall_ms, tokens, reply)
        return self._unknown("finish_unknown", wall_ms, tokens, reply)


def _wall(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def _exception_status(exc, default: int) -> int:
    value = getattr(exc, "status_code", None)
    return value if isinstance(value, int) and 100 <= value <= 599 else default
