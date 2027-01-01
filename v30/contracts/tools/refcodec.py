"""Independent stdlib oracle for the K0.3 point frame. Not a runtime dependency."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from hmac import compare_digest
from types import MappingProxyType

DOMAIN = b"pgagent:v30:point.binding:v1\0"
FRAME_MAX, STATE_MAX, OFFER_MAX = 1 << 20, 1 << 16, 64
U32, U64 = (1 << 32) - 1, (1 << 64) - 1
FIELDS = frozenset(range(22))
FACTS = ("started", "model-batch", "tools-done", "answer-candidate", "user-reply", "child-done", "known-failure")
OPS = ("ask", "run-batch", "publish", "request-input", "delegate", "stop")
MODES = ("normal", "answer-only", "review-only")


class FrameError(ValueError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def need(ok, code):
    if not ok:
        raise FrameError(code)


def head(major, arg):
    """Emit preferred RFC 8949 argument width for a validated unsigned value."""
    if arg < 24:
        return bytes([major * 32 + arg])
    for ai, width in enumerate((1, 2, 4, 8), 24):
        if arg < 1 << (width * 8):
            return bytes([major * 32 + ai]) + arg.to_bytes(width, "big")
    raise FrameError("INTEGER_RANGE")


class Writer:
    def __init__(self):
        self.data = bytearray()

    def append(self, part):
        need(len(part) <= FRAME_MAX - len(self.data), "FRAME_TOO_LARGE")
        self.data += part

    def arg(self, major, n):
        self.append(head(major, n))

    def uint(self, n, max_value=U64, code="INTEGER_RANGE"):
        need(type(n) is int, "WRONG_TYPE")
        need(0 <= n <= max_value, code)
        self.arg(0, n)

    def blob(self, value, kind):
        if kind in {"id", "text"}:
            need(type(value) is str, "WRONG_TYPE")
            need(kind != "id" or value, "EMPTY_IDENTITY")
            need(len(value) <= FRAME_MAX, "FRAME_TOO_LARGE")
            try:
                raw = value.encode("utf-8", "strict")
            except UnicodeEncodeError:
                raise FrameError("INVALID_UTF8") from None
            major = 3
        else:
            need(type(value) is bytes, "WRONG_TYPE")
            raw, major = value, 2
            check_blob_len(kind, len(raw))
        self.arg(major, len(raw))
        self.append(raw)

    def array(self, value, size=None):
        need(type(value) in (list, tuple), "WRONG_TYPE")
        n = len(value)
        need(size is None or n == size, "ARRAY_LENGTH")
        self.arg(4, n)
        return n


def check_blob_len(kind, n):
    if kind == "digest":
        need(n == 32, "DIGEST_LENGTH")
    elif kind == "state":
        need(n <= STATE_MAX, "STATE_TOO_LARGE")
    elif kind == "id":
        need(n > 0, "EMPTY_IDENTITY")


def encode_value(w, key, value):
    if key in range(1, 6):
        w.blob(value, "id")
    elif key in (0, 6, 7, 16):
        if key == 0:
            need(type(value) is int, "WRONG_TYPE")
            need(value == 1, "UNSUPPORTED_VERSION")
        w.uint(value)
    elif key in (8, 9, 10, 11, 12, 13, 14, 15, 17):
        if key == 13 and value is None:
            w.append(b"\xf6")
        else:
            w.blob(value, "digest")
    elif key == 18:
        w.array(value, 3)
        for i, limit in enumerate((U32, U64, U64)):
            w.uint(value[i], limit)
    elif key == 19:
        w.array(value)
        for fact in value:
            w.array(fact, 4)
            kind, ref, summary, truncated = fact
            w.uint(kind, len(FACTS) - 1, "INVALID_DISCRIMINANT")
            w.uint(ref, U32)
            w.blob(summary, "text")
            need(type(truncated) is bool, "WRONG_TYPE")
            w.append(b"\xf5" if truncated else b"\xf4")
    elif key == 20:
        need(type(value) in (list, tuple), "WRONG_TYPE")
        need(len(value) <= OFFER_MAX, "TOO_MANY_OFFERS")
        w.array(value)
        seen = set()
        for offer in value:
            w.array(offer, 3)
            ident, action, steps = offer
            w.uint(ident, U32)
            need(ident not in seen, "DUPLICATE_OFFER_ID")
            seen.add(ident)
            n = w.array(action)
            need(1 <= n <= 2, "ARRAY_LENGTH")
            op = action[0]
            w.uint(op, len(OPS) - 1, "INVALID_DISCRIMINANT")
            need(n == (1 if op == 5 else 2), "ARRAY_LENGTH")
            if op == 0:
                w.uint(action[1], len(MODES) - 1, "INVALID_DISCRIMINANT")
            elif op != 5:
                w.uint(action[1], U32)
            w.uint(steps, U32)
    else:
        w.blob(value, "state")


@dataclass(frozen=True)
class SealedFrame:
    canonical: bytes
    binding: bytes


def seal(fields):
    """Encode typed values keyed by wire key; key 11 is derived, never supplied."""
    need(type(fields) is dict, "WRONG_TYPE")
    need(all(type(key) is int and key in FIELDS and key != 11 for key in fields), "UNKNOWN_KEY")
    need(fields.keys() == FIELDS - {11}, "ROOT_LENGTH")
    state = fields[21]
    need(type(state) is bytes, "WRONG_TYPE")
    check_blob_len("state", len(state))
    w = Writer()
    w.arg(5, 22)
    for key in range(22):
        w.uint(key)
        encode_value(w, key, sha256(state).digest() if key == 11 else fields[key])
    canonical = bytes(w.data)
    return SealedFrame(canonical, sha256(DOMAIN + canonical).digest())


class Reader:
    def __init__(self, raw):
        self.raw = raw
        self.pos = 0

    def take(self, size):
        need(size <= self.remaining(), "TRUNCATED")
        begin, self.pos = self.pos, self.pos + size
        return self.raw[begin:self.pos]

    def remaining(self):
        return len(self.raw) - self.pos

    def peek(self):
        need(self.pos < len(self.raw), "TRUNCATED")
        return self.raw[self.pos]

    def token(self):
        n = self.take(1)[0]
        major, ai = divmod(n, 32)
        need(ai not in (28, 29, 30) and not (ai == 31 and major not in (2, 3, 4, 5)), "INVALID_HEADER")
        need(ai != 31, "INDEFINITE")
        return n

    def arg(self, expect):
        major, ai = divmod(self.token(), 32)
        need(major == expect, "WRONG_TYPE")
        if ai < 24:
            return ai
        width = 1 << (ai - 24)
        arg = int.from_bytes(self.take(width), "big")
        need(arg >= (24, 256, 65536, 1 << 32)[ai - 24], "NON_SHORTEST")
        return arg

    def uint(self, max_value=U64, code="INTEGER_RANGE"):
        n = self.arg(0)
        need(n <= max_value, code)
        return n

    def blob(self, kind):
        text = kind in ("id", "text")
        n = self.arg(3 if text else 2)
        check_blob_len(kind, n)
        payload = self.take(n)
        if text:
            try:
                return payload.decode("utf-8", "strict")
            except UnicodeDecodeError:
                raise FrameError("INVALID_UTF8") from None
        return payload

    def simple(self, *accepted):
        n = self.token()
        need(n in accepted, "WRONG_TYPE")
        return n

    def array(self, size=None):
        n = self.arg(4)
        need(size is None or n == size, "ARRAY_LENGTH")
        return n


def decode_value(r, key):
    if key in range(1, 6):
        return r.blob("id")
    if key in (0, 6, 7, 16):
        n = r.uint()
        need(key != 0 or n == 1, "UNSUPPORTED_VERSION")
        return n
    if key in (8, 9, 10, 11, 12, 13, 14, 15, 17):
        if key == 13 and r.peek() == 0xf6:
            r.simple(0xf6)
            return None
        return r.blob("digest")
    if key == 18:
        r.array(3)
        return (r.uint(U32), r.uint(), r.uint())
    if key == 19:
        n = r.array()
        need(n <= r.remaining() // 5, "TRUNCATED")
        facts = []
        for _ in range(n):
            r.array(4)
            facts.append((r.uint(len(FACTS) - 1, "INVALID_DISCRIMINANT"), r.uint(U32),
                          r.blob("text"), r.simple(0xf4, 0xf5) == 0xf5))
        return tuple(facts)
    if key == 20:
        n = r.array()
        need(n <= OFFER_MAX, "TOO_MANY_OFFERS")
        need(n <= r.remaining() // 5, "TRUNCATED")
        seen, offers = set(), []
        for _ in range(n):
            r.array(3)
            ident = r.uint(U32)
            need(ident not in seen, "DUPLICATE_OFFER_ID")
            seen.add(ident)
            size = r.array()
            need(1 <= size <= 2, "ARRAY_LENGTH")
            op = r.uint(len(OPS) - 1, "INVALID_DISCRIMINANT")
            need(size == (1 if op == 5 else 2), "ARRAY_LENGTH")
            action = (op,) if op == 5 else (op, r.uint(2, "INVALID_DISCRIMINANT") if op == 0 else r.uint(U32))
            offers.append((ident, action, r.uint(U32)))
        return tuple(offers)
    return r.blob("state")


def inspect(raw):
    """Inspect one canonical frame without asserting external identity."""
    need(type(raw) is bytes, "WRONG_TYPE")
    need(raw, "EMPTY_FRAME")
    need(len(raw) <= FRAME_MAX, "FRAME_TOO_LARGE")
    r = Reader(raw)
    need(r.arg(5) == 22, "ROOT_LENGTH")
    fields, prev = {}, -1
    for _ in range(22):
        key = r.uint(21, "UNKNOWN_KEY")
        need(key not in fields, "DUPLICATE_KEY")
        need(key > prev, "KEY_ORDER")
        fields[key] = decode_value(r, key)
        prev = key
    need(not r.remaining(), "TRAILING_BYTES")
    need(compare_digest(fields[11], sha256(fields[21]).digest()), "STATE_DIGEST_MISMATCH")
    return MappingProxyType(fields)


@dataclass(frozen=True)
class _VerifiedFrame:
    canonical: bytes
    binding: bytes
    fields: MappingProxyType


def verify(raw, expected_binding):
    fields = inspect(raw)
    need(type(expected_binding) is bytes and len(expected_binding) == 32, "BINDING_LENGTH")
    binding = sha256(DOMAIN + raw).digest()
    need(compare_digest(binding, expected_binding), "BINDING_MISMATCH")
    return _VerifiedFrame(raw, binding, fields)


def project(frame):
    need(type(frame) is _VerifiedFrame, "WRONG_TYPE")
    f = frame.fields
    offers = []
    for ident, action, minimum in f[20]:
        op = {"op": OPS[action[0]]}
        if action[0] != 5:
            op["arg"] = MODES[action[1]] if action[0] == 0 else action[1]
        offers.append({"id": ident, "operation": op, "min_steps": minimum})
    return {
        "decision": {"point_no": str(f[6]), "revision": str(f[7]), "binding": frame.binding.hex()},
        "steps_left": f[18][0], "tokens_left": str(f[18][1]), "time_left_ms": str(f[18][2]),
        "facts": [{"kind": FACTS[k], "reference": r, "summary": s, "truncated": t} for k, r, s, t in f[19]],
        "offers": offers, "state": list(f[21]),
    }
