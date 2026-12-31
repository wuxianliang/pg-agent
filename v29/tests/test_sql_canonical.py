#!/usr/bin/env python3
"""SQL/Rust canonical JSON codec equivalence against the frozen SQL domain.

The frozen ``v29_cordis.canonical_json`` (step 7) and Rust's ``strict_json``
use short escapes (``\\n``, ``\\t``) while the frozen Python envelope domain
uses ``\\u00xx`` for every control character.  This gate proves the new
boundary codec produces bytes that are *identical* to the SQL function for a
control-bearing corpus, and that the two frozen domains really diverge (so the
codec is not redundant).  A scratch PostgreSQL is used; no provider, network,
or file IO beyond the disposable cluster.
"""
from __future__ import annotations

import hashlib
import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402
from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json  # noqa: E402
from v29.contracts.sql_canonical import (  # noqa: E402
    SqlCanonicalError,
    decode,
    digest,
    encode,
    parse_sql_canonical_json,
    sql_canonical_json_bytes,
)
from v29.exec.tool_result import project_process_response  # noqa: E402

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


CORPUS = [
    {"a": 1},
    {"a": [1, True, None, "x"]},
    {"s": "plain"},
    {"s": "line\nbreak"},
    {"s": "tab\there"},
    {"s": "cr\rlf\n"},
    {"s": "\b\f\v"},
    {"s": "\x01\x1f"},
    {"s": "\x7f"},
    {"s": '"\\\n\x01é/😀'},
    {"s": "line\u000a-snowman-☃"},
    {"k\n": "v", "a": 0},
    {"nested": {"z": [{"b": "\n", "a": "\t"}], "a": None}},
    {"s": "～€"},
]


def static_boundary_checks() -> None:
    """C6 negatives and the explicit narrow-adapter surface."""
    check(sql_canonical_json_bytes is encode and parse_sql_canonical_json is decode,
          "the explicit SQL names are the same codec, not a second implementation")

    # NUL is legal JSON but not representable in PostgreSQL jsonb: it must be
    # refused before SQL admission, never discovered inside the server.
    for value, label in (
        ({"s": "\x00"}, "U+0000 value"),
        ({"\x00": 1}, "U+0000 key"),
        ({"nested": [{"s": "a\x00b"}]}, "nested U+0000"),
    ):
        try:
            encode(value)
        except SqlCanonicalError:
            check(True, f"{label} is refused by the SQL codec")
        else:
            raise AssertionError(f"{label} must be refused before jsonb admission")
    try:
        decode(b'{"s":"\\u0000"}')
    except SqlCanonicalError:
        check(True, "SQL bytes that would decode to NUL are refused")
    else:
        raise AssertionError("NUL cannot be admitted through SQL canonical bytes")

    # Strictness keeps a single representation per value.
    for raw, label in (
        (b'{"a":1,"a":2}', "duplicate object key"),
        (b'{"a":1, "b":2}', "non-canonical whitespace"),
        (b'{"b":1,"a":2}', "unsorted object keys"),
        (b'{"a":"\\u0041"}', "escaped non-control scalar"),
        (b'{"a":1.0}', "floating point number"),
        (b'{"a":1e2}', "exponent number"),
        (b'{"a":"\\u000a"}', "public-domain long control escape"),
        (b'{"a":01}', "non-JSON leading zero"),
    ):
        try:
            decode(raw)
        except SqlCanonicalError:
            check(True, f"{label} is not SQL canonical")
        else:
            raise AssertionError(f"{label} must be rejected")
    for value, label in (({"n": 1.0}, "float"), ({"s": "\ud800"}, "lone surrogate"),
                         ({"\ud800": 1}, "lone surrogate key"),
                         ({"k": object()}, "unsupported object")):
        try:
            encode(value)
        except SqlCanonicalError:
            check(True, f"{label} is outside the codec domain")
        else:
            raise AssertionError(f"{label} must be rejected")

    # Depth limits are the parser's own bound, never a Python RecursionError.
    deep = {"a": 0}
    for _ in range(2000):
        deep = {"a": deep}
    try:
        encode(deep)
    except SqlCanonicalError:
        check(True, "over-deep nesting is a codec refusal")
    else:
        raise AssertionError("over-deep nesting must be refused")
    try:
        decode(b"[" * 2000 + b"0" + b"]" * 2000)
    except SqlCanonicalError:
        check(True, "over-deep canonical input is a codec refusal")
    else:
        raise AssertionError("over-deep canonical input must be refused")

    # C6 wrong-domain digest negative: the SQL digest of a control-bearing
    # preimage is not the public-domain digest, and neither codec accepts the
    # other domain's bytes.
    value = {"body": {"kind": "model_call", "result": {"text": "第一行\n第二行"}}}
    sql_bytes = encode(value)
    public_bytes = canonical_json_bytes(value)
    check(sql_bytes != public_bytes, "control-bearing preimage diverges across the two frozen domains")
    check(digest(value) == hashlib.sha256(sql_bytes).hexdigest(),
          "the SQL digest is sha256 over SQL canonical bytes")
    check(digest(value) != hashlib.sha256(public_bytes).hexdigest(),
          "a wrong-domain digest is not silently equal")
    try:
        decode(public_bytes)
    except SqlCanonicalError:
        check(True, "SQL codec rejects public-domain bytes")
    else:
        raise AssertionError("public-domain bytes must not decode as SQL canonical")
    try:
        parse_canonical_json(sql_bytes)
    except Exception:
        check(True, "public parser rejects SQL-domain bytes")
    else:
        raise AssertionError("SQL-domain bytes must not parse as public canonical")


def rust_projection_vector() -> None:
    """C3 pinned Rust ``tool_result_projection_bytes`` vector for a real newline.

    ``project_process_response`` is the Python re-computation of Rust
    ``process_executor::tool_result_projection_bytes``; the byte literal below
    is the Rust canonical form (short ``\\n`` escape, sorted keys).  The live
    end-to-end Rust comparison runs in ``test_settlement_projection.py``.
    """
    payload = b'{"v":2,"ok":true,"result":{"value":{"text":"a\\nb"}}}\n'
    body, exact, exact_digest = project_process_response(payload)
    expected = b'{"kind":"tool_call","result":{"output":{"text":"a\\nb"},"status":"ok","usage":null}}'
    check(body == {"kind": "tool_call", "result": {
        "output": {"text": "a\nb"}, "status": "ok", "usage": None}},
        "the process frame decodes to the semantic tool body")
    check(exact == expected, f"projection bytes match the Rust canonical vector: {exact!r}")
    check(exact_digest == hashlib.sha256(expected).hexdigest(),
          "the projection digest is sha256 over the Rust canonical bytes")
    check(exact == sql_canonical_json_bytes(body),
          "the projection uses the shared SQL/Rust codec")
    check(exact != canonical_json_bytes(body),
          "the projection must not use the public long-escape domain")
    wrong = exact.replace(b'\\n', b'\\u000a')
    check(hashlib.sha256(wrong).hexdigest() != exact_digest,
          "a wrong-domain projection digest is not silently accepted")


def static_checks() -> None:
    check(encode({"a": [1, True, None, "x"]}) == b'{"a":[1,true,null,"x"]}',
          "compact encoding matches the frozen compact form")
    check(encode({"s": "a\nb"}) == b'{"s":"a\\nb"}', "newline uses the short escape")
    check(encode({"s": "a\tb\rc\bd\fe"}) == b'{"s":"a\\tb\\rc\\bd\\fe"}',
          "all short escapes are used")
    check(encode({"s": "\x01\x1f"}) == b'{"s":"\\u0001\\u001f"}',
          "other C0 controls use lowercase \\u00xx")
    check(encode({"s": "\x7f é 😀"}) == '{"s":"\x7f é 😀"}'.encode(),
          "DEL and non-ASCII scalars stay raw UTF-8")
    check(encode({"b": 1, "a": 2}) == b'{"a":2,"b":1}', "keys sort by UTF-8 bytes")
    check(decode(encode({"s": "a\nb"})) == {"s": "a\nb"}, "decode round-trips the codec")
    for value, label in (({"n": 1.0}, "float"), ({"s": "\ud800"}, "lone surrogate")):
        try:
            encode(value)
        except SqlCanonicalError:
            check(True, f"{label} is outside the codec domain")
        else:
            raise AssertionError(f"{label} must be rejected")
    try:
        decode(b'{"a":"\\u000a"}')
    except SqlCanonicalError:
        check(True, "the Python-domain control escape is not accepted as SQL canonical")
    else:
        raise AssertionError("\\u000a must not decode as SQL canonical")
    try:
        decode(b'{ "a":1}')
    except SqlCanonicalError:
        check(True, "non-canonical whitespace is rejected")
    else:
        raise AssertionError("whitespace must be rejected")
    check(decode(encode({"a": 1})) == {"a": 1}, "decode accepts its own encoding")
    check(digest({"s": "a\nb"}) == hashlib.sha256(b'{"s":"a\\nb"}').hexdigest(),
          "digest is sha256 over SQL canonical bytes")


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _strings(key)
            yield from _strings(item)


def live_checks() -> None:
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "sql-canonical")
    connection = cluster.connect()
    try:
        registry = migrations._load_step_registry(profile="g4v2")
        applied = migrations._apply_registered_steps(connection, registry)
        check(tuple(applied) == migrations.G4V2_REQUIRED_VERSIONS,
              "g4v2 chain applied for the canonical probe")
        for index, value in enumerate(CORPUS):
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT convert_to(v29_cordis.canonical_json(%s::jsonb), 'UTF8')",
                    (json.dumps(value, ensure_ascii=False),),
                )
                sql_bytes = bytes(cursor.fetchone()[0])
            connection.rollback()
            codec_bytes = encode(value)
            check(sql_bytes == codec_bytes,
                  f"corpus[{index}] codec is byte-identical to the frozen SQL domain: "
                  f"sql={sql_bytes!r} codec={codec_bytes!r}")
            check(decode(sql_bytes) == value, f"corpus[{index}] decodes from SQL bytes")
            python_bytes = canonical_json_bytes(value)
            has_short_escape = any(
                char in "\b\t\n\f\r" for text in _strings(value) for char in text)
            if has_short_escape:
                check(python_bytes != sql_bytes,
                      f"corpus[{index}] proves the frozen Python domain diverges on short escapes")
                try:
                    parse_canonical_json(sql_bytes)
                except Exception:
                    check(True, f"corpus[{index}] SQL bytes are not Python-canonical")
                else:
                    raise AssertionError("SQL canonical bytes unexpectedly parsed as Python canonical")
            else:
                check(python_bytes == sql_bytes,
                      f"corpus[{index}] non-short-escape bytes agree across both domains")

        # The frozen advance guard is literally this comparison; a control-bearing
        # settlement envelope must satisfy it with the codec and fail with the
        # Python encoder.
        envelope = {"v": 1, "class": "success", "claim": {"attempt": 1, "fence": 1, "owner": "w"},
                    "body": {"kind": "model_call", "result": {"text": "第一行\n第二行"}}}
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT convert_to(v29_cordis.canonical_json(%s::jsonb), 'UTF8') = %s::bytea, "
                "       convert_to(v29_cordis.canonical_json(%s::jsonb), 'UTF8') = %s::bytea",
                (json.dumps(envelope, ensure_ascii=False), encode(envelope),
                 json.dumps(envelope, ensure_ascii=False), canonical_json_bytes(envelope)),
            )
            codec_ok, python_ok = cursor.fetchone()
        connection.rollback()
        check(codec_ok is True, "a control-bearing advance envelope passes the frozen canonical guard with the codec")
        check(python_ok is False, "the same envelope fails the guard with the frozen Python encoder")

        control_free = {"v": 1, "class": "success", "claim": {"attempt": 1, "fence": 1, "owner": "w"},
                        "body": {"kind": "model_call", "result": {"text": "single line"}}}
        check(encode(control_free) == canonical_json_bytes(control_free),
              "control-free payloads are byte-identical across both frozen domains")
    finally:
        connection.close()
        cluster.destroy()
        check(migrations._cleanup_proof_ok(cluster.cleanup_proof),
              "scratch cleanup proof is complete")


def main() -> int:
    static_checks()
    static_boundary_checks()
    rust_projection_vector()
    live_checks()
    print(f"[passed] v29 sql canonical codec; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
