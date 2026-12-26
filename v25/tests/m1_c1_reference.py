"""Independent Python reference for the v25 M1 C1 provider contract.

This module is deliberately self-contained.  It uses the Python oracle source
only as a specification and does not import v15/v24 code or any sibling gate.
It performs no network, database, or subprocess I/O.
"""

import argparse
import datetime
import decimal
import hashlib
import json
import math
import pathlib
import re
import sys
import zoneinfo

MODEL = "deepseek-flash"
ENDPOINT = "https://api.deepseek.com/chat/completions"
TIMEOUT_MAX_S = 239.0
DEFAULT_COMPLETION_CAP = 256
MAX_COMPLETION_CAP = 512
FRAMING_MARGIN = 256
MAX_TOOL_CALLS = 16
PRICING_REVISION = "deepseek-2026-09-29"
TZIF_SHA256 = "64ffc2e43a94435a043c040d1d3af7e92d031adc78e7737af1861baa4eeef3e6"
TZIF_BYTES = 561

SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9_-]")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
DECIMAL_RE = re.compile(r"^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$")
COUNT_RE = re.compile(r"^[0-9]+$")
CAUSES = frozenset({"start", "steer", "respond", "continuation", "spawn"})
REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
TZIF_PATH = REPO_ROOT / "v25" / "rust" / "crates" / "pump" / "resources" / "asia_shanghai.tzif"
CONTROLS_PATH = REPO_ROOT / "v25" / "tests" / "fixtures" / "c1_controls.json"
GOLDEN_PATH = REPO_ROOT / "v24" / "b0" / "golden" / "provider_requests_v1.json"


class TzifUnavailable(RuntimeError):
    pass


def canonical_text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def canonical_bytes(value):
    return canonical_text(value).encode("utf-8")


def sha256_text(raw):
    return hashlib.sha256(raw).hexdigest()


def int_token(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def exact_count(value):
    if isinstance(value, bool) or type(value) is not int or value < 0:
        return None
    return decimal.Decimal(value)


def validate_timeout(timeout_s):
    if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)):
        return False
    return 0 < timeout_s <= TIMEOUT_MAX_S


def lease_ms(timeout_s):
    if not validate_timeout(timeout_s):
        raise ValueError("timeout_s")
    return min((int(math.ceil(timeout_s)) + 60) * 1000, 300000)


def timeout_ms(timeout_s):
    if not validate_timeout(timeout_s):
        raise ValueError("timeout_s")
    return int(float(timeout_s) * 1000)


def safe_name(key):
    if not isinstance(key, str) or not key:
        raise ValueError("key")
    base = SAFE_NAME_RE.sub("_", key).strip("_")[:80] or "tool"
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:8]
    return (base + "_" + digest)[:128]


def v2_provider_name(key):
    if SAFE_NAME_RE.sub("_", key).strip("_") == key and len(key) <= 80:
        return key
    return safe_name(key)


def build_tool_map(pins):
    empty = {"by_provider": {}, "by_key": {}, "descriptors": {}}
    if not pins:
        return None, empty, []
    by_provider = {}
    by_key = {}
    descriptors = {}
    order = []
    for pin in pins:
        if not isinstance(pin, dict) or pin.get("released_at") is not None:
            continue
        key = pin.get("key")
        if not isinstance(key, str) or not key:
            return "pin_invalid", None, None
        if key in by_key:
            return "duplicate_pin_key", None, None
        descriptor = pin.get("descriptor")
        tool = descriptor.get("tool") if isinstance(descriptor, dict) else None
        if not isinstance(descriptor, dict) or not isinstance(tool, dict):
            return "descriptor_invalid", None, None
        version = descriptor.get("v")
        is_v2 = type(version) is int and version == 2
        if is_v2:
            tool_key = tool.get("key")
            if (not isinstance(tool_key, str) or tool_key != key
                    or tool_key == "agent.spawn"):
                return "descriptor_invalid", None, None
        elif version != 1:
            return "descriptor_invalid", None, None
        parameters = tool.get("parameters")
        if not isinstance(parameters, dict) or parameters.get("type") != "object":
            return "descriptor_invalid", None, None
        description = tool.get("description", "")
        if not isinstance(description, str):
            return "descriptor_invalid", None, None
        name = v2_provider_name(key) if is_v2 else safe_name(key)
        if name in by_provider:
            return "tool_name_collision", None, None
        by_provider[name] = key
        by_key[key] = name
        descriptors[key] = {
            "name": name,
            "description": description,
            "parameters": parameters,
        }
        order.append(key)
    tools = [
        {"type": "function",
         "function": {"name": item["name"],
                      "description": item["description"],
                      "parameters": item["parameters"]}}
        for item in descriptors.values()
    ]
    return tools, {"by_provider": by_provider, "by_key": by_key,
                   "descriptors": descriptors}, order


def validate_history(messages, has_tools):
    seen_ids = set()
    for item in messages:
        if not isinstance(item, dict) or not isinstance(item.get("role"), str):
            return "history_invalid"
        role = item["role"]
        if role in ("system", "user"):
            if not isinstance(item.get("content"), str):
                return "history_invalid"
        elif role == "assistant":
            if "content" in item and not isinstance(item["content"], (str, type(None))):
                return "history_invalid"
            calls = item.get("tool_calls")
            if calls is None:
                continue
            if not isinstance(calls, list):
                return "history_invalid"
            if has_tools and not isinstance(item.get("reasoning_content"), str):
                return "history_missing_reasoning"
            for call in calls:
                if (not isinstance(call, dict)
                        or not isinstance(call.get("id"), str)
                        or not isinstance(call.get("name"), str)
                        or not isinstance(call.get("arguments"), str)):
                    return "history_invalid"
                if call["id"] in seen_ids:
                    return "history_duplicate_tool_call_id"
                seen_ids.add(call["id"])
        elif role == "tool":
            if (not isinstance(item.get("tool_call_id"), str)
                    or item["tool_call_id"] not in seen_ids
                    or not isinstance(item.get("content"), str)):
                return "history_invalid"
        else:
            return "history_invalid"
    return None


def provider_messages(messages):
    out = []
    for item in messages:
        role = item.get("role")
        if role in ("system", "user"):
            out.append({"role": role, "content": item["content"]})
        elif role == "assistant":
            message = {"role": "assistant", "content": item.get("content", "")}
            if isinstance(item.get("reasoning_content"), str):
                message["reasoning_content"] = item["reasoning_content"]
            calls = item.get("tool_calls")
            if calls:
                message["tool_calls"] = [
                    {"id": call["id"], "type": "function",
                     "function": {"name": call["name"],
                                  "arguments": call["arguments"]}}
                    for call in calls
                ]
            out.append(message)
        elif role == "tool":
            out.append({"role": "tool", "tool_call_id": item["tool_call_id"],
                        "content": item["content"]})
        else:
            raise ValueError("history_invalid")
    return out


def initial_messages(request, cause, history):
    appended = []
    if cause in ("start", "spawn"):
        source = request.get("input")
        messages = source.get("messages") if isinstance(source, dict) else None
        if not isinstance(messages, list) or not messages:
            return "input_messages_missing", None, None
        seed = []
        for item in messages:
            if (not isinstance(item, dict)
                    or item.get("role") not in ("system", "user")
                    or not isinstance(item.get("content"), str)):
                return "input_messages_invalid", None, None
            seed.append({"role": item["role"], "content": item["content"]})
        return None, list(seed), appended
    if not isinstance(history, list) or not history:
        return "history_missing", None, None
    messages = [dict(item) for item in history]
    if cause == "steer":
        instruction = request.get("instruction")
        if not isinstance(instruction, str) or not instruction:
            return "instruction_invalid", None, None
        appended.append({"role": "user", "content": instruction})
    elif cause == "respond":
        response = request.get("response")
        if not isinstance(response, dict):
            return "response_invalid", None, None
        appended.append({"role": "user", "content": canonical_text(response)})
    messages.extend(appended)
    return None, messages, appended


def default_config():
    return {"credentials_present": True, "body_byte_ceiling": None, "timeout_s": 120.0}


def merged_config(config):
    merged = default_config()
    if isinstance(config, dict):
        merged.update(config)
    return merged


def build_prepared(effect, history=None, pins=None, config=None):
    cfg = merged_config(config)
    timeout_s = cfg.get("timeout_s")
    if not validate_timeout(timeout_s):
        return {"ok": False, "reason": "timeout_invalid"}
    if cfg.get("credentials_present") is not True:
        return {"ok": False, "reason": "credentials_absent"}
    request = effect.get("request") if isinstance(effect, dict) else None
    if not isinstance(request, dict):
        return {"ok": False, "reason": "request_invalid"}
    cause = request.get("cause")
    if cause not in CAUSES:
        return {"ok": False, "reason": "request_invalid"}
    reserve = request.get("reserve")
    tokens = reserve.get("tokens") if isinstance(reserve, dict) else None
    if isinstance(tokens, bool) or not isinstance(tokens, int) or tokens <= 0:
        return {"ok": False, "reason": "reserve_zero"}

    error, messages, _appended = initial_messages(request, cause, history)
    if error is not None:
        return {"ok": False, "reason": error}
    tools, tool_map, tool_order = build_tool_map(pins)
    if isinstance(tools, str) and tool_map is None:
        return {"ok": False, "reason": tools}
    history_error = validate_history(messages, bool(tools))
    if history_error is not None:
        return {"ok": False, "reason": history_error}
    try:
        wire_messages = provider_messages(messages)
    except ValueError:
        return {"ok": False, "reason": "history_invalid"}

    body = {"model": MODEL, "messages": wire_messages, "stream": False}
    if tools:
        body["tools"] = tools
    body_without_cap = canonical_bytes(body)
    estimate = len(body_without_cap) + FRAMING_MARGIN
    body_bytes = estimate - FRAMING_MARGIN
    ceiling = cfg.get("body_byte_ceiling")
    if ceiling is not None and body_bytes > ceiling:
        return {"ok": False, "reason": "body_too_large"}
    output = request.get("input", {})
    cap = output.get("max_output_tokens") if isinstance(output, dict) else None
    if cap is None:
        cap = DEFAULT_COMPLETION_CAP
    if isinstance(cap, bool) or not isinstance(cap, int):
        return {"ok": False, "reason": "max_output_tokens_invalid"}
    cap = max(1, min(cap, MAX_COMPLETION_CAP))
    available = tokens - estimate
    max_tokens = min(cap, available)
    if max_tokens < 1:
        if ceiling is None:
            return {"ok": False, "reason": "reserve_insufficient"}
        max_tokens = min(cap, tokens)
    body["max_tokens"] = max_tokens
    request_bytes = canonical_bytes(body)
    call_timeout_ms = timeout_ms(timeout_s)
    prepared = {
        "admission_required": call_timeout_ms + 5000,
        "body": body,
        "body_sha256": sha256_text(request_bytes),
        "endpoint": ENDPOINT,
        "estimate": estimate,
        "lease_ms": lease_ms(timeout_s),
        "max_tokens": max_tokens,
        "messages": wire_messages,
        "model": MODEL,
        "request_bytes_hex": request_bytes.hex(),
        "reserve_tokens": tokens,
        "timeout_ms": call_timeout_ms,
        "tool_map": tool_map,
        "tool_order": tool_order,
    }
    return {"ok": True, "prepared": prepared}


def build_case(case):
    data = case.get("input", case)
    source = case.get("source", "")
    if source == "deepseek.lease_ms" or (isinstance(data, dict) and set(data) == {"timeout_s"}):
        try:
            return {"lease_ms": lease_ms(data.get("timeout_s"))}
        except ValueError:
            return {"ok": False, "reason": "timeout_invalid"}
    if source == "deepseek.provider_tool_name" or isinstance(data, str):
        try:
            return {"name": safe_name(data)}
        except ValueError:
            return {"ok": False, "reason": "pin_invalid"}
    result = build_prepared(
        {"request": data.get("request") if isinstance(data, dict) else None},
        data.get("history") if isinstance(data, dict) else None,
        data.get("pins") if isinstance(data, dict) else None,
        data.get("adapter_config") if isinstance(data, dict) else None,
    )
    if not result["ok"]:
        return result
    prepared = result["prepared"]
    mode = data.get("output_mode") if isinstance(data, dict) else None
    if mode == "prepared":
        return {"ok": True, "prepared": prepared}
    return {
        "body": prepared["body"],
        "body_sha256": prepared["body_sha256"],
        "estimate": prepared["estimate"],
        "max_tokens": prepared["max_tokens"],
    }


def projection_byte_case(data):
    raw = canonical_bytes(data)
    return {
        "expected_hex": raw.hex(),
        "expected_length": len(raw),
        "expected_sha256": sha256_text(raw),
        "expected_text": raw.decode("utf-8"),
    }


def projection_descriptor_pool(projection_cases):
    pool = {}
    for case in projection_cases:
        if case.get("kind") != "byte":
            continue
        data = case.get("input")
        if isinstance(data, dict) and isinstance(data.get("name"), str):
            pool[data["name"]] = data
    return pool


def projection_descriptor_from_input(data, key):
    if not isinstance(data, dict):
        return None
    return {"v": 2, "tool": {
        "key": key,
        "description": data.get("description"),
        "parameters": data.get("parameters"),
    }}


def validate_projection_pin(pin):
    tools, meta, _order = build_tool_map([pin])
    if meta is None:
        return {"accepted": False, "reason": tools}
    key = pin.get("key")
    projected = meta["descriptors"].get(key)
    if (not isinstance(projected, dict) or not isinstance(tools, list)
            or len(tools) != 1 or not isinstance(tools[0], dict)
            or tools[0].get("type") != "function"
            or tools[0].get("function") != projected):
        return {"accepted": False, "reason": "descriptor_invalid"}
    return {"accepted": True, "projected": projected}


def v1_baseline_rows_match(rows):
    if not isinstance(rows, list):
        return False
    try:
        golden_cases = load_json(GOLDEN_PATH).get("cases")
    except Exception:
        return False
    if not isinstance(golden_cases, list) or len(golden_cases) != len(rows):
        return False
    golden = dict((case.get("id"), case) for case in golden_cases
                  if isinstance(case, dict))
    row_ids = [row.get("id") for row in rows if isinstance(row, dict)]
    if (len(row_ids) != len(rows)
            or not all(isinstance(row_id, str) for row_id in row_ids)
            or not all(isinstance(case_id, str) for case_id in golden)
            or sorted(row_ids) != sorted(golden)):
        return False
    for row in rows:
        case = golden.get(row.get("id"))
        if not isinstance(case, dict):
            return False
        try:
            raw = bytes.fromhex(case.get("expected_hex", ""))
        except (TypeError, ValueError):
            return False
        if (len(raw) != case.get("expected_length")
                or sha256_text(raw) != case.get("expected_sha256")
                or row.get("expected_length") != case.get("expected_length")
                or row.get("expected_sha256") != case.get("expected_sha256")):
            return False
    return True


def projection_table_case(case, projection_inputs=None):
    case_id = case.get("id")
    rows = case.get("input")
    pool = projection_inputs or {}
    if case_id == "provider.safe_name_mapping":
        projection_keys = None
        if not isinstance(rows, list) or not rows:
            return {"projection_keys": []}
        for row in rows:
            if not isinstance(row, dict):
                return {"projection_keys": []}
            descriptor_key = row.get("descriptor_key")
            descriptor = projection_descriptor_from_input(pool.get(descriptor_key), descriptor_key)
            pin = {"key": row.get("pin_key"), "released_at": None,
                   "descriptor": descriptor}
            result = validate_projection_pin(pin)
            actual = "accepted" if result["accepted"] else result["reason"]
            if (actual != row.get("expected") or not result["accepted"]
                    or result["projected"].get("name") != row.get("name")):
                return {"projection_keys": []}
            current_keys = list(result["projected"].keys())
            if projection_keys is None:
                projection_keys = current_keys
            elif current_keys != projection_keys:
                return {"projection_keys": []}
        return {"projection_keys": projection_keys or []}
    if case_id == "provider.key_mismatch":
        if not isinstance(rows, list) or not rows:
            return {"check_before_projection": False}
        checked = True
        for row in rows:
            if not isinstance(row, dict):
                return {"check_before_projection": False}
            descriptor_key = row.get("descriptor_key")
            source = pool.get("read")
            if not isinstance(source, dict):
                checked = False
                continue
            descriptor = projection_descriptor_from_input(source, descriptor_key)
            pin = {"key": row.get("pin_key"), "released_at": None,
                   "descriptor": descriptor}
            result = validate_projection_pin(pin)
            actual = "accepted" if result["accepted"] else result["reason"]
            if actual != row.get("expected") or result["accepted"]:
                checked = False
        return {"check_before_projection": checked}
    if case_id == "provider.v1_bytes_unchanged":
        policy = "read_only_baseline" if v1_baseline_rows_match(rows) else "baseline_mismatch"
        return {"policy": policy,
                "source": "v24/b0/golden/provider_requests_v1.json"}
    return {"ok": False, "reason": "unknown_projection_table"}


def load_pinned_zone():
    if not TZIF_PATH.exists():
        raise TzifUnavailable("missing pinned v25/rust/crates/pump/resources/asia_shanghai.tzif")
    raw = TZIF_PATH.read_bytes()
    if len(raw) != TZIF_BYTES or sha256_text(raw) != TZIF_SHA256:
        raise TzifUnavailable("pinned Asia/Shanghai TZif identity mismatch")
    with TZIF_PATH.open("rb") as handle:
        return zoneinfo.ZoneInfo.from_file(handle, key="Asia/Shanghai")


def aware_datetime(value):
    return (isinstance(value, datetime.datetime)
            and value.tzinfo is not None
            and value.tzinfo.utcoffset(value) is not None)


def is_peak_pinned(at):
    if not aware_datetime(at):
        return None
    local = at.astimezone(load_pinned_zone())
    if local.weekday() >= 5:
        return False
    clock = local.time()
    morning = datetime.time(9, 0) <= clock < datetime.time(12, 0)
    afternoon = datetime.time(14, 0) <= clock < datetime.time(18, 0)
    return morning or afternoon


def decimal_context():
    return decimal.Context(prec=28, rounding=decimal.ROUND_HALF_EVEN)


def decimal_from_string(text):
    if not isinstance(text, str) or not DECIMAL_RE.fullmatch(text):
        raise ValueError("unsupported decimal input")
    value = decimal.Decimal(text)
    if not value.is_finite():
        raise ValueError("unsupported decimal input")
    return value


def decimal_quantize_case(text):
    try:
        value = decimal_from_string(text)
        with decimal.localcontext(decimal_context()):
            result = value.quantize(decimal.Decimal("1e-12"), rounding=decimal.ROUND_HALF_UP)
        return str(result)
    except decimal.InvalidOperation:
        return "ERR:InvalidOperation"
    except (ValueError, decimal.DecimalException):
        return "ERR:UnsupportedInput"


def count_from_string(text):
    if not isinstance(text, str) or not COUNT_RE.fullmatch(text):
        raise ValueError("unsupported count")
    return decimal.Decimal(text)


def price_arithmetic_case(data):
    try:
        if not isinstance(data, dict) or type(data.get("peak")) is not bool:
            raise ValueError("peak")
        hit = count_from_string(data.get("hit"))
        miss = count_from_string(data.get("miss"))
        output = count_from_string(data.get("output"))
        peak = data["peak"]
        million = decimal.Decimal(1000000)
        with decimal.localcontext(decimal_context()):
            if peak:
                miss_rate = decimal.Decimal("0.30") / million
                hit_rate = decimal.Decimal("0.006") / million
                output_rate = decimal.Decimal("1.20") / million
            else:
                miss_rate = decimal.Decimal("0.15") / million
                hit_rate = decimal.Decimal("0.003") / million
                output_rate = decimal.Decimal("0.60") / million
            cost = miss * miss_rate + hit * hit_rate + output * output_rate
            if not cost.is_finite():
                raise ValueError("non-finite cost")
            result = cost.quantize(decimal.Decimal("1e-12"), rounding=decimal.ROUND_HALF_UP)
        return str(result)
    except decimal.InvalidOperation:
        return "ERR:InvalidOperation"
    except (ValueError, decimal.DecimalException):
        return "ERR:UnsupportedInput"


def compute_cost_decimal(model, miss_tokens, hit_tokens, completion_tokens, at):
    if model != MODEL:
        return None
    peak = is_peak_pinned(at)
    if peak is None:
        return None
    miss = exact_count(miss_tokens)
    hit = exact_count(hit_tokens)
    completion = exact_count(completion_tokens)
    if miss is None or hit is None or completion is None:
        return None
    million = decimal.Decimal(1000000)
    with decimal.localcontext(decimal_context()):
        if peak:
            miss_rate = decimal.Decimal("0.30") / million
            hit_rate = decimal.Decimal("0.006") / million
            output_rate = decimal.Decimal("1.20") / million
        else:
            miss_rate = decimal.Decimal("0.15") / million
            hit_rate = decimal.Decimal("0.003") / million
            output_rate = decimal.Decimal("0.60") / million
        cost = miss * miss_rate + hit * hit_rate + completion * output_rate
        if not cost.is_finite():
            return None
        return cost.quantize(decimal.Decimal("1e-12"), rounding=decimal.ROUND_HALF_UP)


def parse_pricing_instant(value):
    if isinstance(value, datetime.datetime):
        return value
    if not isinstance(value, dict):
        return value
    kind = value.get("kind")
    text = value.get("value")
    if kind in ("aware_iso", "naive_iso") and isinstance(text, str):
        return datetime.datetime.fromisoformat(text)
    if kind == "non_datetime":
        return text
    return value


def adapter_cost(model, usage, priced_at):
    if not isinstance(usage, dict):
        return None
    prompt = int_token(usage.get("prompt_tokens"))
    completion = int_token(usage.get("completion_tokens"))
    if prompt is None or completion is None:
        return None
    hit = int_token(usage.get("prompt_cache_hit_tokens"))
    miss = int_token(usage.get("prompt_cache_miss_tokens"))
    if hit is None or miss is None:
        hit, miss = 0, prompt
    try:
        at = parse_pricing_instant(priced_at)
        peak = is_peak_pinned(at)
        if peak is None:
            return None
        cost = compute_cost_decimal(model, miss, hit, completion, at)
    except Exception:
        return None
    if cost is None or not isinstance(cost, decimal.Decimal) or not cost.is_finite():
        return None
    return {"peak": peak, "cost_usd": str(cost)}


def adapter_price_case(data):
    if not isinstance(data, dict):
        return None
    cost = adapter_cost(data.get("model", MODEL), data.get("usage"), data.get("at"))
    if cost is None:
        return None
    return cost["cost_usd"]


def usage_from_message(usage):
    if not isinstance(usage, dict):
        return None, None
    return int_token(usage.get("prompt_tokens")), int_token(usage.get("completion_tokens"))


def usage_result(tokens, wall_ms):
    if tokens is None:
        return {"text": None}
    return {"text": None, "usage": {"tokens": tokens, "wall_ms": wall_ms}}


def reply_dict(finish, content, prompt, completion, wall_ms, reasoning,
               response_id, metadata):
    return {
        "finish_kind": finish if isinstance(finish, str) else "unknown",
        "content": content if isinstance(content, str) else None,
        "tool_calls": None,
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "wall_ms": wall_ms,
        "reasoning_content": reasoning,
        "response_id": response_id,
        "provider_metadata": metadata,
    }


def unknown_outcome(reason, wall_ms, tokens=None, reply=None):
    return {"class": "unknown", "result": usage_result(tokens, wall_ms),
            "reply": reply, "assistant_message": None, "tool_calls": None,
            "reason": reason}


def failure_outcome(reason, tokens, wall_ms, reply=None):
    return {"class": "failure", "result": usage_result(tokens, wall_ms),
            "reply": reply, "assistant_message": None, "tool_calls": None,
            "reason": reason}


def response_bytes(data):
    if "raw_hex" in data:
        return bytes.fromhex(data["raw_hex"])
    if "raw" in data and isinstance(data["raw"], str):
        return bytes.fromhex(data["raw"])
    if "raw_text" in data:
        return data["raw_text"].encode("utf-8")
    if "raw_object" in data:
        return canonical_bytes(data["raw_object"])
    return b""


def interpret_core(prepared, status, raw, wall_ms, priced_at=None):
    if 300 <= status <= 399:
        return unknown_outcome("http_3xx", wall_ms)
    if status in (408, 429) or 500 <= status <= 599:
        return unknown_outcome("http_" + str(status), wall_ms)
    if 400 <= status <= 499:
        return failure_outcome("http_status", 0, wall_ms)
    if status != 200:
        return unknown_outcome("http_" + str(status), wall_ms)
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return unknown_outcome("response_not_json", wall_ms)
    if not isinstance(body, dict):
        return unknown_outcome("response_not_object", wall_ms)
    if "model" in body and body.get("model") != MODEL:
        return unknown_outcome("model_mismatch", wall_ms)
    choices = body.get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        return unknown_outcome("choices_invalid", wall_ms)
    choice = choices[0]
    finish = choice.get("finish_reason")
    message = choice.get("message")
    if not isinstance(message, dict):
        return unknown_outcome("message_invalid", wall_ms)
    usage = body.get("usage")
    prompt, completion = usage_from_message(usage)
    if not isinstance(usage, dict) or prompt is None or completion is None:
        return unknown_outcome("usage_invalid", wall_ms)
    tokens = prompt + completion
    content = message.get("content")
    reasoning = message.get("reasoning_content")
    if reasoning is not None and not isinstance(reasoning, str):
        return unknown_outcome("reasoning_invalid", wall_ms, tokens)
    response_id = body.get("id") if isinstance(body.get("id"), str) else None
    if response_id is not None and not ID_RE.fullmatch(response_id):
        response_id = None
    metadata = {
        "finish_reason": finish if isinstance(finish, str) else None,
        "model": body.get("model") if isinstance(body.get("model"), str) else None,
        "response_id": response_id,
        "pricing_revision": PRICING_REVISION,
    }
    cost = adapter_cost(MODEL, usage, priced_at)
    if cost is not None:
        metadata.update(cost)
    reply = reply_dict(finish, content, prompt, completion, wall_ms,
                       reasoning, response_id, metadata)

    if finish == "content_filter":
        return failure_outcome("content_filter", tokens, wall_ms, reply)
    if finish == "tool_calls":
        return interpret_tool_calls(prepared, message, content, reply, tokens, wall_ms)
    if finish == "stop":
        calls = message.get("tool_calls")
        if calls is not None and not isinstance(calls, list):
            return unknown_outcome("contradictory_finish", wall_ms, tokens, reply)
        if isinstance(calls, list) and calls:
            return unknown_outcome("contradictory_finish", wall_ms, tokens, reply)
        if not isinstance(content, str):
            return unknown_outcome("content_missing", wall_ms, tokens, reply)
        result = {"final": {"text": content}}
        result["usage"] = {"tokens": tokens, "wall_ms": wall_ms}
        assistant = {"role": "assistant", "content": content}
        if reasoning is not None:
            assistant["reasoning_content"] = reasoning
        return {"class": "success", "result": result, "reply": reply,
                "assistant_message": assistant, "tool_calls": None, "reason": None}
    if finish in ("length", "aborted", "insufficient_system_resource", "other", None):
        return unknown_outcome("finish_" + str(finish), wall_ms, tokens, reply)
    return unknown_outcome("finish_unknown", wall_ms, tokens, reply)


def interpret_tool_calls(prepared, message, content, reply, tokens, wall_ms):
    calls = message.get("tool_calls")
    if not isinstance(calls, list):
        return unknown_outcome("tool_calls_missing", wall_ms, tokens, reply)
    if len(calls) == 0:
        return failure_outcome("zero_tool_calls", tokens, wall_ms, reply)
    if len(calls) > MAX_TOOL_CALLS:
        return failure_outcome("too_many_tool_calls", tokens, wall_ms, reply)
    if content is not None and not isinstance(content, str):
        return unknown_outcome("contradictory_content", wall_ms, tokens, reply)
    by_provider = prepared.get("tool_map", {}).get("by_provider", {})
    parsed = []
    ids = set()
    for call in calls:
        if not isinstance(call, dict):
            return failure_outcome("tool_call_invalid", tokens, wall_ms, reply)
        ident = call.get("id")
        function = call.get("function")
        if (not isinstance(ident, str) or not ident
                or not isinstance(function, dict)
                or not isinstance(function.get("name"), str)
                or not isinstance(function.get("arguments"), str)):
            return failure_outcome("tool_call_invalid", tokens, wall_ms, reply)
        if ident in ids:
            return failure_outcome("duplicate_tool_call_id", tokens, wall_ms, reply)
        ids.add(ident)
        name = function["name"]
        key = by_provider.get(name)
        if key is None:
            return failure_outcome("unknown_tool_name", tokens, wall_ms, reply)
        try:
            args = json.loads(function["arguments"])
        except (json.JSONDecodeError, TypeError):
            return failure_outcome("invalid_tool_arguments", tokens, wall_ms, reply)
        if not isinstance(args, dict):
            return failure_outcome("invalid_tool_arguments", tokens, wall_ms, reply)
        parsed.append({"provider_id": ident, "provider_name": name,
                       "key": key, "args": args,
                       "arguments": function["arguments"]})
    result = {"tool_calls": [{"key": item["key"], "args": item["args"]} for item in parsed]}
    if isinstance(content, str):
        result["text"] = content
    result["usage"] = {"tokens": tokens, "wall_ms": wall_ms}
    assistant = {
        "role": "assistant",
        "content": content if isinstance(content, str) else "",
        "tool_calls": [
            {"id": item["provider_id"], "type": "function",
             "name": item["provider_name"], "arguments": item["arguments"]}
            for item in parsed
        ],
    }
    if reply.get("reasoning_content") is not None:
        assistant["reasoning_content"] = reply["reasoning_content"]
    return {"class": "success", "result": result, "reply": reply,
            "assistant_message": assistant, "tool_calls": parsed, "reason": None}


def interpret_case(case):
    data = case.get("input", case)
    prepared = data.get("prepared") if isinstance(data, dict) else None
    if not isinstance(prepared, dict):
        prepared = {"tool_map": {"by_provider": {}, "by_key": {}, "descriptors": {}}}
    raw = response_bytes(data)
    return interpret_core(prepared, data.get("status"), raw, data.get("wall_ms", 0),
                          data.get("priced_at"))


def build_history(records):
    seed = None
    timeline = []
    tools = {}
    for record in records:
        payload = record.get("payload", {}) if isinstance(record, dict) else {}
        if record.get("event_type") == "effect_prepared":
            if seed is None and isinstance(payload.get("seed_messages"), list):
                seed = payload["seed_messages"]
            appended = payload.get("appended_messages")
            if isinstance(appended, list):
                for message in appended:
                    timeline.append(("message", message))
        elif record.get("event_type") == "dispatch_finished":
            if payload.get("kind") == "model_call" and isinstance(payload.get("assistant_message"), dict):
                timeline.append(("assistant", record.get("effect_id"), payload["assistant_message"]))
                tools.setdefault(record.get("effect_id"), [])
            elif payload.get("kind") == "tool_call" and isinstance(payload.get("tool_message"), dict):
                parent = payload.get("parent_effect_id")
                ordinal = payload.get("ordinal")
                if isinstance(parent, str) and isinstance(ordinal, int):
                    tools.setdefault(parent, []).append((ordinal, payload["tool_message"]))
    messages = []
    for item in timeline:
        if item[0] == "assistant":
            messages.append(item[2])
            for _ordinal, message in sorted(tools.get(item[1], []), key=lambda pair: pair[0]):
                messages.append(message)
        else:
            messages.append(item[1])
    return (seed or []) + messages


def history_next_case(case):
    data = case.get("input", case)
    if "records" in data:
        history = build_history(data["records"])
    else:
        history = data.get("history")
    result = build_prepared({"request": data.get("request")}, history,
                            data.get("pins"), data.get("adapter_config"))
    if not result["ok"]:
        return result
    prepared = result["prepared"]
    if data.get("output_mode") == "prepared":
        return {"ok": True, "history": history, "prepared": prepared}
    return {"body": prepared["body"], "messages": prepared["messages"]}


def deadline_case(data):
    deadline = data.get("deadline_ms", 0)
    join_budget = data.get("join_budget_ms", 5000)
    join_deadline = deadline + join_budget
    original_ticket = data.get("original_ticket")
    original_epoch = data.get("driver_epoch")
    main_registered = data.get("main_registered") is not False
    registered_helpers = list(data.get("helpers", []))
    checks = []
    counts = {}
    completion = None
    expired_at_phase = None
    expiry_latch = None
    error_latch = None
    transport_error_kind = None
    clear_attempts = 0
    write_evidence = "indeterminate"
    main_termination = None
    main_join = None
    helper_terminations = {}
    helper_joins = {}
    shutdowns = []
    foreign_ignored = 0

    for event in data.get("events", []):
        kind = event.get("type")
        counts[kind] = counts.get(kind, 0) + 1
        at = event.get("at", 0)
        if kind == "check":
            phase = event.get("phase")
            if at >= deadline:
                checks.append({"phase": phase, "at": at, "result": "expired"})
                if expired_at_phase is None:
                    expired_at_phase = phase
                if expiry_latch is None:
                    expiry_latch = at
            else:
                checks.append({"phase": phase, "at": at, "result": "proceed",
                               "remaining_ms": deadline - at})
        elif kind == "completion":
            if event.get("ticket") != original_ticket or event.get("driver_epoch") != original_epoch:
                foreign_ignored += 1
            elif completion is None:
                completion = {"at": at, "timeliness": "timely" if at < deadline else "late"}
        elif kind == "main_termination":
            if main_termination is None:
                main_termination = at
        elif kind == "main_join":
            if main_join is None:
                main_join = at
        elif kind == "helper_termination":
            helper = event.get("helper")
            if helper not in helper_terminations:
                helper_terminations[helper] = at
        elif kind == "helper_join":
            helper = event.get("helper")
            if helper not in helper_joins:
                helper_joins[helper] = at
        elif kind == "write_evidence" and event.get("value") in (
                "zero_http_write_observed", "http_write_observed", "indeterminate"):
            evidence = event["value"]
            if ((write_evidence == "indeterminate"
                 and evidence in ("zero_http_write_observed", "http_write_observed"))
                    or (write_evidence == "zero_http_write_observed"
                        and evidence == "http_write_observed")):
                write_evidence = evidence
        elif kind in ("transport_error", "tls_error_swallowed"):
            if error_latch is None:
                error_latch = at
                transport_error_kind = event.get("kind", kind)
        elif kind == "clear_latch_attempt":
            clear_attempts += 1
        elif kind == "shutdown":
            shutdowns.append({"at": at, "ok": event.get("ok") is True})
            if event.get("ok") is not True and error_latch is None:
                error_latch = at
                transport_error_kind = "shutdown_failed"

    def before_or_at(value, bound):
        return value is not None and value <= bound

    missing_main = []
    if main_registered:
        if not before_or_at(main_termination, join_deadline):
            missing_main.append("termination")
        if not before_or_at(main_join, join_deadline):
            missing_main.append("join")
    missing_helpers = []
    for helper in registered_helpers:
        missing = []
        if not before_or_at(helper_terminations.get(helper), join_deadline):
            missing.append("termination")
        if not before_or_at(helper_joins.get(helper), join_deadline):
            missing.append("join")
        if missing:
            missing_helpers.append({"helper": helper, "missing": missing})
    join_timeout = bool(missing_main or missing_helpers)
    handle_facts_complete = not missing_main and not missing_helpers
    all_helpers_joined = all(helper in helper_joins for helper in registered_helpers)
    lifecycle_terminal = (completion is not None or expiry_latch is not None
                          or error_latch is not None or join_timeout)
    release_allowed = lifecycle_terminal and not join_timeout
    lifecycle_accounting = {
        "active_unlock_allowed": release_allowed,
        "debt_retention_required": join_timeout,
        "finished_settle_write_allowed": release_allowed,
        "handle_facts_complete": handle_facts_complete,
        "permit_return_allowed": release_allowed,
        "qualification_release_allowed": release_allowed,
    }
    if completion is not None and completion["timeliness"] == "late":
        outcome_hint = "deadline_exceeded" if expired_at_phase is not None else "late_completion_uncertain"
    elif completion is not None:
        outcome_hint = "completed"
    elif expired_at_phase is not None:
        outcome_hint = "deadline_exceeded"
    elif error_latch is not None:
        outcome_hint = "transport_error"
    else:
        outcome_hint = "incomplete"

    return {
        "all_helpers_joined": all_helpers_joined,
        "checks": checks,
        "completion": completion if completion is not None else {"timeliness": "absent"},
        "event_counts": counts,
        "expired_at_phase": expired_at_phase,
        "foreign_facts_ignored": foreign_ignored,
        "helper_joins": helper_joins,
        "helper_terminations": helper_terminations,
        "join_deadline_ms": join_deadline,
        "join_timeout": join_timeout,
        "known_not_sent_allowed": (write_evidence == "zero_http_write_observed"
                                   and completion is None and lifecycle_terminal
                                   and not join_timeout and handle_facts_complete),
        "latch": {
            "clear_attempts": clear_attempts,
            "error_at": error_latch,
            "error_latched": error_latch is not None,
            "expiry_at": expiry_latch,
            "expiry_latched": expiry_latch is not None,
        },
        "lifecycle_accounting": lifecycle_accounting,
        "main_join": main_join,
        "main_termination": main_termination,
        "missing_confirmations": {"helpers": missing_helpers, "main": missing_main},
        "outcome_hint": outcome_hint,
        "process_exit_required": join_timeout,
        "qualification_release_allowed": release_allowed,
        "shutdowns": shutdowns,
        "transport_error_kind": transport_error_kind,
        "write_evidence": write_evidence,
    }


def base64_encode(raw):
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    out = []
    for index in range(0, len(raw), 3):
        chunk = raw[index:index + 3]
        padded = chunk + b"\x00" * (3 - len(chunk))
        value = (padded[0] << 16) | (padded[1] << 8) | padded[2]
        chars = [alphabet[(value >> 18) & 63], alphabet[(value >> 12) & 63],
                 alphabet[(value >> 6) & 63], alphabet[value & 63]]
        if len(chunk) == 1:
            chars[2] = "="
            chars[3] = "="
        elif len(chunk) == 2:
            chars[3] = "="
        out.append("".join(chars))
    return "".join(out)


def fake_lifecycle_case(data):
    scenario = data.get("scenario")
    behavior = data.get("behavior")
    deadline_ms = data.get("deadline_ms")
    original_ticket = data.get("original_ticket")
    original_epoch = data.get("original_epoch")
    completion_ticket = data.get("completion_ticket")
    completion_epoch = data.get("completion_epoch")
    provenance = data.get("completion_provenance")
    try:
        validation_body = bytes.fromhex(data.get("response_body_hex", ""))
    except (ValueError, TypeError):
        return {"ok": False, "reason": "bad_fake_lifecycle_body_hex"}
    body_len = len(validation_body)
    prefix = data.get("stdout_prefix")
    foreign_ticket_bad = (provenance != "foreign_ticket" or not completion_ticket or not completion_epoch
                          or completion_ticket == original_ticket or completion_epoch != original_epoch)
    foreign_epoch_bad = (provenance != "foreign_epoch" or not completion_ticket or not completion_epoch
                         or completion_ticket != original_ticket or completion_epoch == original_epoch)
    if (not isinstance(deadline_ms, int) or deadline_ms <= 0 or not original_ticket or not original_epoch
            or (scenario == "foreign_ticket" and foreign_ticket_bad)
            or (scenario == "foreign_epoch" and foreign_epoch_bad)
            or (scenario not in ("foreign_ticket", "foreign_epoch")
                and (provenance != "original" or completion_ticket is not None or completion_epoch is not None))
            or (scenario in ("baseline_completion", "delayed_completion") and behavior != "complete_response")
            or (scenario == "no_completion_hang" and behavior != "hang")
            or (scenario == "eof_no_output" and behavior != "no_output")
            or (scenario == "eof_partial_output" and (behavior != "nonzero_exit" or not isinstance(prefix, int)
                                                      or prefix < 0 or prefix >= body_len))
            or data.get("write") != "full" or data.get("consumes_stdin") is not True):
        return {"ok": False, "reason": "bad_fake_lifecycle_input"}
    if scenario == "delayed_completion" and data.get("delay_ms", 0) <= 0:
        return {"ok": False, "reason": "bad_fake_lifecycle_delay"}
    if scenario == "join_timeout_residual_pipe" and behavior != "residual_pipe":
        return {"ok": False, "reason": "bad_fake_lifecycle_residual"}
    try:
        scripted_body = bytes.fromhex(data.get("response_body_hex", ""))
    except ValueError:
        return {"ok": False, "reason": "bad_fake_lifecycle_body_hex"}
    prefix = data.get("stdout_prefix")
    observed = scripted_body if prefix is None else scripted_body[:prefix]
    response = {"status": data.get("response_status") if observed else None,
                "byte_length": len(observed), "sha256": hashlib.sha256(observed).hexdigest(),
                "complete_body": prefix is None and bool(observed)}
    foreign = int(bool(completion_ticket and completion_ticket != original_ticket) or
                  bool(completion_epoch and completion_epoch != original_epoch))
    residual = behavior == "residual_pipe"
    if behavior == "hang":
        result = {"transport_result": "deadline_exceeded", "uncertainty": "deadline_exceeded", "completion": "absent",
                  "expired_at_phase": "body_buffer", "join_timeout": False, "process_exit_required": False, "shutdown_present": True}
        response["complete_body"] = False
    elif behavior in ("no_output", "nonzero_exit"):
        result = {"transport_result": "transport_error", "uncertainty": "transport_error", "completion": "absent",
                  "expired_at_phase": None, "join_timeout": False, "process_exit_required": False, "shutdown_present": False}
        response["complete_body"] = False
        if behavior == "no_output":
            response.update({"status": None, "byte_length": 0,
                             "sha256": hashlib.sha256(b"").hexdigest()})
    elif foreign:
        result = {"transport_result": "transport_error", "uncertainty": "backend_outcome_contradictory", "completion": "absent",
                  "expired_at_phase": None, "join_timeout": False, "process_exit_required": False, "shutdown_present": False}
    elif residual:
        result = {"transport_result": "deadline_exceeded", "uncertainty": "join_timeout", "completion": "timely",
                  "expired_at_phase": "interpret_pre", "join_timeout": True, "process_exit_required": True, "shutdown_present": False}
        response["complete_body"] = False
    elif behavior == "complete_response":
        result = {"transport_result": "completed", "uncertainty": "certain", "completion": "timely",
                  "expired_at_phase": None, "join_timeout": False, "process_exit_required": False, "shutdown_present": False}
    else:
        return {"ok": False, "reason": "unknown_fake_lifecycle_behavior"}
    helpers = ["fake-stderr", "fake-stdin", "fake-stdout"]
    complete_helpers = ["fake-stdin"] if residual else list(helpers)
    release = not residual and not foreign
    accounting = {"active_unlock_allowed": release, "debt_retention_required": residual,
                  "finished_settle_write_allowed": release, "handle_facts_complete": not residual,
                  "permit_return_allowed": release, "qualification_release_allowed": release}
    output = {"scenario": scenario, "write_evidence": "http_write_observed",
              "main_registered": True, "main_termination_present": True, "main_join_present": True,
              "registered_helpers": helpers, "helper_terminations_present": complete_helpers,
              "helper_joins_present": complete_helpers, "all_helpers_joined": not residual,
              "handle_facts_complete": not residual, "lifecycle_accounting": accounting,
              "response": response, "authorization_present": True, "foreign_facts_ignored": foreign}
    output.update(result)
    return output

def secret_case(data):
    sentinel = data.get("sentinel", "")
    secret = sentinel.encode("utf-8")
    needles = (
        ("raw", sentinel),
        ("hex", secret.hex()),
        ("base64", base64_encode(secret)),
    )
    matches = []
    artifacts = data.get("artifacts", [])
    for artifact in artifacts:
        name = artifact.get("name", "artifact")
        if "text_hex" in artifact:
            try:
                artifact_bytes = bytes.fromhex(artifact["text_hex"])
            except ValueError:
                text = ""
            else:
                try:
                    text = artifact_bytes.decode("utf-8", "strict")
                except UnicodeDecodeError:
                    text = artifact_bytes.decode("utf-8", "replace")
        else:
            text = str(artifact.get("text", ""))
        for encoding, needle in needles:
            if needle and needle in text:
                matches.append({"artifact": name, "encoding": encoding})
    stripped = []
    leaked_environment = []
    controlled_injection = False
    environment = data.get("environment", {})
    for key, value in environment.items():
        key_text = str(key)
        upper = key_text.upper()
        controlled = key_text == "PG_AGENT_C1_SENTINEL_SECRET"
        if controlled and value == sentinel:
            controlled_injection = True
            continue
        provider_scoped = upper.startswith("DEEPSEEK") or upper.startswith("OPENAI") or upper.startswith("PG")
        if provider_scoped:
            stripped.append(key_text)
        value_text = str(value)
        if sentinel and any(needle and needle in value_text for _encoding, needle in needles):
            leaked_environment.append(key_text)
    return {
        "artifact_count": len(artifacts),
        "controlled_injection_present": controlled_injection,
        "environment_leaks": sorted(leaked_environment),
        "matches": matches,
        "sentinel_present": bool(matches or leaked_environment),
        "stripped_environment_keys": sorted(stripped),
    }


def b0_response_facts(response, raw, wall_ms, outcome, authorization_present):
    reply = outcome.get("reply") if isinstance(outcome, dict) else None
    metadata = reply.get("provider_metadata") if isinstance(reply, dict) else None
    return {
        "authorization_present": authorization_present is True,
        "byte_length": len(raw),
        "bytes_hex": raw.hex(),
        "complete_body": True,
        "metadata": metadata,
        "result": "completed",
        "sha256": sha256_text(raw),
        "status": response.get("status"),
        "uncertainty": "certain",
        "wall_ms": wall_ms,
    }


def run_b0_chain(chain):
    config = chain.get("adapter_config")
    pins = chain.get("pins")
    authorization_present = merged_config(config).get("credentials_present") is True
    start = build_prepared(chain["start_effect"], None, pins, config)
    if not start["ok"]:
        return {"ok": False, "stage": "request1_build", "reason": start["reason"]}
    first_prepared = start["prepared"]
    first_response = chain["first_response"]
    first_raw = response_bytes(first_response)
    first_wall_ms = first_response.get("wall_ms", 0)
    first_outcome = interpret_core(first_prepared, first_response.get("status"),
                                   first_raw, first_wall_ms,
                                   first_response.get("priced_at"))
    if first_outcome["class"] != "success" or not first_outcome["tool_calls"]:
        return {"ok": False, "stage": "first_interpret", "outcome": first_outcome}
    seed_messages = chain["start_effect"]["request"]["input"]["messages"]
    parent = chain.get("parent_effect_id", chain["id"] + ".model1")
    records = [
        {"effect_id": chain["id"] + ".start", "event_type": "effect_prepared",
         "payload": {"seed_messages": seed_messages, "appended_messages": []}},
        {"effect_id": parent, "event_type": "dispatch_finished",
         "payload": {"kind": "model_call", "assistant_message": first_outcome["assistant_message"]}},
        {"effect_id": chain["id"] + ".tool1", "event_type": "dispatch_finished",
         "payload": {"kind": "tool_call", "parent_effect_id": parent, "ordinal": 0,
                     "tool_message": chain["tool_message"]}},
    ]
    history = build_history(records)
    continuation = build_prepared(chain["continuation_effect"], history, pins, config)
    if not continuation["ok"]:
        return {"ok": False, "stage": "request2_build", "reason": continuation["reason"]}
    second_prepared = continuation["prepared"]
    final_response = chain["final_response"]
    final_raw = response_bytes(final_response)
    final_wall_ms = final_response.get("wall_ms", 0)
    final_outcome = interpret_core(second_prepared, final_response.get("status"),
                                   final_raw, final_wall_ms,
                                   final_response.get("priced_at"))
    return {
        "ok": True,
        "first_outcome_class": first_outcome["class"],
        "final_outcome_class": final_outcome["class"],
        "first_response_facts": b0_response_facts(
            first_response, first_raw, first_wall_ms, first_outcome, authorization_present),
        "final_response_facts": b0_response_facts(
            final_response, final_raw, final_wall_ms, final_outcome, authorization_present),
        "history": history,
        "request1": first_prepared,
        "request2": second_prepared,
    }


def load_json(path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def expect_subset(expected, actual):
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return False
        for key, value in expected.items():
            if key not in actual or not expect_subset(value, actual[key]):
                return False
        return True
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(expected) != len(actual):
            return False
        return all(expect_subset(left, right) for left, right in zip(expected, actual))
    return expected == actual


def run_control_case(case):
    kind = case.get("kind")
    data = case.get("input", {})
    if kind == "build":
        return build_case({"input": data})
    if kind == "interpret":
        return interpret_case({"input": data})
    if kind == "history_next":
        return history_next_case({"input": data})
    if kind == "decimal_quantize":
        return {"value": decimal_quantize_case(data)}
    if kind == "price_arithmetic":
        return {"value": price_arithmetic_case(data)}
    if kind == "adapter_price":
        return {"value": adapter_price_case(data)}
    if kind == "deadline":
        return deadline_case(data)
    if kind == "secret":
        return secret_case(data)
    if kind == "fake_lifecycle":
        return fake_lifecycle_case(data)
    return {"ok": False, "reason": "unknown_control_kind"}


def validate_controls(controls, tzif_available, failures):
    cases = controls.get("cases", [])
    ids = [case.get("id") for case in cases]
    if len(ids) != len(set(ids)):
        failures.append({"id": "controls", "error": "duplicate case id"})
    case_by_id = dict((case.get("id"), case) for case in cases)
    chain_rows = controls.get("b0_chains", [])
    chain_ids = set(chain.get("id") for chain in chain_rows
                    if isinstance(chain, dict) and isinstance(chain.get("id"), str)) if isinstance(chain_rows, list) else set()
    coverage_target_ids = set(case_by_id) | chain_ids
    required_rows = {
        "build.timeout_boundaries",
        "build.max_output_tokens_boundaries",
        "build.body_byte_ceiling",
        "build.credentials_absent",
        "build.non_dict_pin_skip",
        "build.tool_v1_v2_collision",
        "build.duplicate_pin_key",
        "interpret.classification_rows",
        "interpret.pricing_before_finish",
        "history.no_seed_empty_prefix",
        "history.later_seed_adopted",
        "history.orphan_not_projected",
        "history.duplicate_tool_result_preserved",
        "history.stable_ordinal",
        "history.ordinal_bool_accepted",
        "pricing.transition_pairs",
        "pricing.dst_peak",
        "pricing.peak_endpoints",
        "pricing.wrapper_invalid_operation_to_none",
        "secret.sentinel_boundaries",
        "b0.full_chain_success",
        "b0.full_chain_known_error",
        "deadline.lifecycle_matrix",
        "fake_lifecycle.real_process_matrix",
    }
    rows = dict((row.get("id"), row) for row in controls.get("coverage_matrix", []))
    for row_id in sorted(required_rows):
        row = rows.get(row_id)
        if row is None:
            failures.append({"id": "controls", "error": "missing coverage row", "row": row_id})
            continue
        for case_id in row.get("case_ids", []):
            if case_id not in coverage_target_ids:
                failures.append({"id": "controls", "error": "coverage row references missing case",
                                 "row": row_id, "case": case_id})
    executed = 0
    skipped_tzif = 0
    for case in cases:
        if "tzif" in case.get("requires", []) and not tzif_available:
            skipped_tzif += 1
            continue
        actual = run_control_case(case)
        executed += 1
        expected = case.get("expect")
        if expected is not None and not expect_subset(expected, actual):
            failures.append({"id": case.get("id"), "expected": expected, "actual": actual})
    return {"cases": len(cases), "executed": executed, "skipped_tzif": skipped_tzif}


def validate_b0_chain_response_facts(chain, result, failures):
    required_fact_keys = {
        "authorization_present", "byte_length", "bytes_hex", "complete_body",
        "metadata", "result", "sha256", "status", "uncertainty", "wall_ms",
    }
    required_result_keys = {
        "ok", "first_outcome_class", "final_outcome_class", "first_response_facts",
        "final_response_facts", "history", "request1", "request2",
    }
    chain_id = chain.get("id")
    valid = True
    if set(result) != required_result_keys:
        failures.append({"id": chain_id, "error": "b0 result shape mismatch",
                         "missing": sorted(required_result_keys - set(result)),
                         "extra": sorted(set(result) - required_result_keys)})
        valid = False
    expected_authorization = merged_config(chain.get("adapter_config")).get("credentials_present") is True
    for facts_key, response_key, prepared_key in (
            ("first_response_facts", "first_response", "request1"),
            ("final_response_facts", "final_response", "request2")):
        facts = result.get(facts_key)
        if not isinstance(facts, dict):
            failures.append({"id": chain_id, "error": "missing response facts", "response": response_key})
            valid = False
            continue
        if set(facts) != required_fact_keys:
            failures.append({"id": chain_id, "error": "response facts shape mismatch",
                             "response": response_key,
                             "missing": sorted(required_fact_keys - set(facts)),
                             "extra": sorted(set(facts) - required_fact_keys)})
            valid = False
        response = chain.get(response_key)
        prepared = result.get(prepared_key)
        if not isinstance(response, dict) or not isinstance(prepared, dict):
            failures.append({"id": chain_id, "error": "response facts input missing",
                             "response": response_key})
            valid = False
            continue
        raw = response_bytes(response)
        wall_ms = response.get("wall_ms", 0)
        outcome = interpret_core(prepared, response.get("status"), raw, wall_ms,
                                 response.get("priced_at"))
        reply = outcome.get("reply") if isinstance(outcome, dict) else None
        expected_metadata = reply.get("provider_metadata") if isinstance(reply, dict) else None
        problems = []
        if facts.get("authorization_present") is not expected_authorization:
            problems.append("authorization_present")
        if facts.get("byte_length") != len(raw):
            problems.append("byte_length")
        if facts.get("bytes_hex") != raw.hex():
            problems.append("bytes_hex")
        if facts.get("complete_body") is not True:
            problems.append("complete_body")
        if facts.get("metadata") != expected_metadata:
            problems.append("metadata")
        if facts.get("result") != "completed":
            problems.append("result")
        if facts.get("sha256") != sha256_text(raw):
            problems.append("sha256")
        if facts.get("status") != response.get("status") or type(response.get("status")) is not int:
            problems.append("status")
        if facts.get("uncertainty") != "certain":
            problems.append("uncertainty")
        if facts.get("wall_ms") != wall_ms:
            problems.append("wall_ms")
        if problems:
            failures.append({"id": chain_id, "error": "response facts mismatch",
                             "response": response_key, "fields": problems})
            valid = False
    return valid


def golden_by_id():
    data = load_json(GOLDEN_PATH)
    return dict((case["id"], case) for case in data["cases"])


def self_check():
    failures = []
    unverified = []
    counts = {"frozen_total": 0, "frozen_passed": 0, "controls_cases": 0,
              "controls_executed": 0, "controls_tzif_skipped": 0,
              "b0_chains_passed": 0, "b0_anchor_cases_passed": 0}

    vector_dir = REPO_ROOT / "v25" / "vectors" / "v5" / "provider"
    build_cases = load_json(vector_dir / "build.json")["cases"]
    history_cases = load_json(vector_dir / "history.json")["cases"]
    interpret_cases = load_json(vector_dir / "interpret.json")["cases"]
    projection_cases = load_json(vector_dir / "projection.json")["cases"]
    pricing_cases = load_json(vector_dir / "pricing.json")["cases"]

    frozen_total = 0
    frozen_passed = 0

    def frozen_check(case_id, actual, expected):
        nonlocal frozen_total, frozen_passed
        frozen_total += 1
        if actual == expected:
            frozen_passed += 1
        else:
            failures.append({"id": case_id, "expected": expected, "actual": actual})

    for case in build_cases:
        frozen_check(case["id"], build_case(case), case["expected"])
    for case in history_cases:
        frozen_check(case["id"], history_next_case(case), case["expected"])
    for case in interpret_cases:
        frozen_check(case["id"], interpret_case(case), case["expected"])
    projection_inputs = projection_descriptor_pool(projection_cases)
    for case in projection_cases:
        if case.get("kind") == "byte":
            actual = projection_byte_case(case["input"])
            expected = dict((key, case[key]) for key in
                            ("expected_hex", "expected_length", "expected_sha256", "expected_text"))
        else:
            actual = projection_table_case(case, projection_inputs)
            expected = case["expected"]
        frozen_check(case["id"], actual, expected)
    for case in pricing_cases:
        if case.get("kind") == "quantize":
            actual = decimal_quantize_case(case["input"])
        else:
            actual = price_arithmetic_case(case["input"])
        frozen_check(case["id"], actual, case["expected"])
    counts["frozen_total"] = frozen_total
    counts["frozen_passed"] = frozen_passed

    tzif_available = False
    if TZIF_PATH.exists():
        raw = TZIF_PATH.read_bytes()
        if len(raw) != TZIF_BYTES or sha256_text(raw) != TZIF_SHA256:
            unverified.append("tzif_identity_mismatch")
        else:
            try:
                load_pinned_zone()
                tzif_available = True
            except Exception as exc:
                unverified.append("tzif_load_failed:" + type(exc).__name__)
    else:
        unverified.append("missing pinned rust tzif resource: v25/rust/crates/pump/resources/asia_shanghai.tzif")

    try:
        controls = load_json(CONTROLS_PATH)
    except Exception as exc:
        failures.append({"id": "controls", "error": "parse/load failure", "detail": type(exc).__name__})
        controls = {"cases": [], "coverage_matrix": [], "b0_chains": []}
    control_counts = validate_controls(controls, tzif_available, failures)
    counts["controls_cases"] = control_counts["cases"]
    counts["controls_executed"] = control_counts["executed"]
    counts["controls_tzif_skipped"] = control_counts["skipped_tzif"]

    try:
        golden = golden_by_id()
    except Exception as exc:
        failures.append({"id": "b0", "error": "golden load failure", "detail": type(exc).__name__})
        golden = {}
    anchor_ids = (
        "provider.success.request1",
        "provider.success.request2",
        "provider.known_error.request1",
        "provider.known_error.request2",
    )
    expected_b0_chains = {
        "b0.success": ["provider.success.request1", "provider.success.request2"],
        "b0.known_error": ["provider.known_error.request1", "provider.known_error.request2"],
    }
    chains = controls.get("b0_chains")
    chain_list = chains if isinstance(chains, list) else []
    chain_ids = [chain.get("id") for chain in chain_list if isinstance(chain, dict)]
    if (not isinstance(chains, list) or len(chain_list) != 2
            or len(chain_ids) != len(chain_list)
            or not all(isinstance(chain_id, str) for chain_id in chain_ids)
            or sorted(chain_ids) != sorted(expected_b0_chains)):
        failures.append({"id": "b0", "error": "b0 chain set mismatch",
                         "expected": sorted(expected_b0_chains), "actual": chain_ids})
    passed_chain_ids = set()
    executed_anchor_ids = set()
    for chain in chain_list:
        if not isinstance(chain, dict):
            continue
        chain_id = chain.get("id")
        expected_anchor_ids = expected_b0_chains.get(chain_id)
        if expected_anchor_ids is None:
            continue
        actual_anchor_ids = chain.get("golden_case_ids")
        if actual_anchor_ids != expected_anchor_ids:
            failures.append({"id": chain_id, "error": "golden case id set mismatch",
                             "expected": expected_anchor_ids, "actual": actual_anchor_ids})
            continue
        try:
            result = run_b0_chain(chain)
        except Exception as exc:
            failures.append({"id": chain_id, "error": "chain execution exception",
                             "detail": type(exc).__name__})
            continue
        if not result.get("ok"):
            failures.append({"id": chain_id, "stage": result.get("stage"),
                             "outcome": result.get("outcome"), "reason": result.get("reason")})
            continue
        chain_ok = True
        if not validate_b0_chain_response_facts(chain, result, failures):
            chain_ok = False
        for request_key, case_id in (("request1", expected_anchor_ids[0]),
                                     ("request2", expected_anchor_ids[1])):
            golden_case = golden.get(case_id)
            if golden_case is None:
                failures.append({"id": chain_id, "error": "missing golden case", "case": case_id})
                chain_ok = False
                continue
            raw_hex = result[request_key]["request_bytes_hex"]
            if (raw_hex != golden_case["expected_hex"]
                    or len(bytes.fromhex(raw_hex)) != golden_case["expected_length"]
                    or sha256_text(bytes.fromhex(raw_hex)) != golden_case["expected_sha256"]):
                failures.append({"id": chain_id, "error": "golden request mismatch", "case": case_id})
                chain_ok = False
            else:
                executed_anchor_ids.add(case_id)
        if result["final_outcome_class"] != "success":
            failures.append({"id": chain_id, "error": "final scripted reply not success"})
            chain_ok = False
        if chain_ok:
            passed_chain_ids.add(chain_id)
    counts["b0_chains_passed"] = len(passed_chain_ids)
    counts["b0_anchor_cases_passed"] = len(executed_anchor_ids.intersection(anchor_ids))
    if counts["b0_chains_passed"] != 2:
        failures.append({"id": "b0", "error": "required chains did not pass",
                         "expected": 2, "actual": counts["b0_chains_passed"]})
    if counts["b0_anchor_cases_passed"] != len(anchor_ids):
        failures.append({"id": "b0", "error": "required golden anchors were not executed",
                         "expected": len(anchor_ids), "actual": counts["b0_anchor_cases_passed"],
                         "missing": sorted(set(anchor_ids) - executed_anchor_ids)})

    status = "pass"
    exit_code = 0
    if failures:
        status = "fail"
        exit_code = 1
    elif unverified:
        status = "unverified"
        exit_code = 2
    summary = {
        "status": status,
        "counts": counts,
        "failures": failures,
        "limitations": [
            "projection table outputs keep the frozen constant-shape schema; row-level validator/projection evidence is enforced internally but not emitted",
            "provider.v1_bytes_unchanged is a constant-policy artifact; the reference mechanically verifies row length/sha256 metadata against read-only golden bytes before emitting the frozen policy token",
        ],
        "unverified": unverified,
        "tzif_available": tzif_available,
    }
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return exit_code


def main(argv):
    parser = argparse.ArgumentParser(description="v25 M1 C1 independent Python reference")
    parser.add_argument("--self-check", action="store_true")
    args = parser.parse_args(argv)
    if args.self_check:
        return self_check()
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
