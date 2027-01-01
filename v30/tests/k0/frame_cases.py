"""Synthetic typed inputs and raw mutation recipes; never imported by product code."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "contracts/tools"))
import refcodec as ref


NAMES = ("empty", "unicode-variants", "state-max", "offers-max", "frame-max")
BOUND_SUMMARY = 1048250  # checked against the precise frame limit by the gate


def fixture(i):
    f = {0: 1, 1: "l", 2: "p", 3: "w", 4: "s", 5: "r", 6: 0, 7: 0,
         8: b"\x08"*32, 9: b"\x09"*32, 10: b"\x0a"*32, 12: b"\x0c"*32,
         13: None, 14: b"\x0e"*32, 15: b"\x0f"*32, 16: 0, 17: b"\x11"*32,
         18: (0, 0, 0), 19: (), 20: (), 21: b""}
    if i == 1:
        f.update({1: "谱系", 3: "工作区", 6: 9007199254740993, 7: ref.U64,
                  13: b"\x0d"*32, 16: 1 << 63, 18: (ref.U32, ref.U64, 1 << 32),
                  19: tuple((j, 24 if j < 2 else ref.U32, "中文é" if j == 0 else "中文e\u0301" if j == 1 else "", j % 2 == 1) for j in range(7)),
                  20: ((ref.U32,(0,0),0),(0,(0,1),23),(24,(0,2),24),(23,(1,255),255),
                       (256,(2,256),256),(65535,(3,65535),65535),(65536,(4,65536),65536),(255,(5,),ref.U32)),
                  21: b"\0\xff\x18"})
    elif i in (2, 5):
        f[21] = b"\xa5" * (ref.STATE_MAX + (i == 5))
    elif i in (3, 6):
        f[20] = tuple((j, (5,), 0) for j in range(ref.OFFER_MAX + (i == 6)))
    elif i in (4, 7):
        f[19] = ((0, 0, "a" * (BOUND_SUMMARY + (i == 7)), False),)
    elif i == 8:
        f[20] = ((0, (5,), 0), (0, (5,), 0))
    return f


def parts(fields):
    """Encode single valid fields for raw-token negative fixtures only."""
    from hashlib import sha256
    return {key: segment(key, sha256(fields[21]).digest() if key == 11 else fields[key]) for key in range(22)}


def segment(key, value):
    w = ref.Writer()
    ref.encode_value(w, key, value)
    return bytes(w.data)


def raw_cases():
    p = parts(fixture(0))
    def mutate(key, replacement, *, wire_key=None):
        return b"\xb6" + b"".join(
            (wire_key if k == key and wire_key is not None else bytes([k])) +
            (replacement if k == key else p[k]) for k in range(22))
    valid = ref.seal(fixture(0)).canonical
    swapped = b"\xb6\0" + p[0] + b"\x02" + p[2] + b"\x01" + p[1] + b"".join(bytes([k])+p[k] for k in range(3,22))
    return {
        "empty-input": (b"", "EMPTY_FRAME"),
        "oversize-first": (b"\xff" * (ref.FRAME_MAX+1), "FRAME_TOO_LARGE"),
        "duplicate-key": (mutate(2, p[2], wire_key=b"\x01"), "DUPLICATE_KEY"),
        "unknown-key": (mutate(21, p[21], wire_key=b"\x16"), "UNKNOWN_KEY"),
        "order": (swapped, "KEY_ORDER"),
        "root-count": (b"\xb5" + valid[1:], "ROOT_LENGTH"),
        "nonshortest-key": (mutate(2, p[2], wire_key=b"\x18\x02"), "NON_SHORTEST"),
        "nonshortest-u64": (mutate(6, b"\x18\x00"), "NON_SHORTEST"),
        "nonshortest-length": (mutate(1, b"\x78\x01x"), "NON_SHORTEST"),
        "truncated": (valid[:-1], "TRUNCATED"),
        "giant-declared": (mutate(19, b"\x9b"+b"\xff"*8), "TRUNCATED"),
        "state-limit": (mutate(21, ref.head(2, ref.STATE_MAX+1) + b"x"*(ref.STATE_MAX+1)), "STATE_TOO_LARGE"),
        "offer-limit": (mutate(20, ref.head(4, 65) + b"\x83\x00\x81\x05\x00"*65), "TOO_MANY_OFFERS"),
        "duplicate-offer": (mutate(20, b"\x82" + b"\x83\x00\x81\x05\x00"*2), "DUPLICATE_OFFER_ID"),
        "float-u64": (mutate(6, bytes.fromhex("fb4340000000000000")), "WRONG_TYPE"),
        "negative-u64": (mutate(6, b"\x20"), "WRONG_TYPE"),
        "u32-overflow": (mutate(18, b"\x83" + ref.head(0, ref.U32+1) + b"\0\0"), "INTEGER_RANGE"),
        "reserved": (mutate(6, b"\x1d"), "INVALID_HEADER"),
        "bad-utf8": (mutate(1, b"\x61\xff"), "INVALID_UTF8"),
        "empty-id": (mutate(1, b"\x60"), "EMPTY_IDENTITY"),
        "indefinite": (mutate(1, b"\x7f"), "INDEFINITE"),
        "indefinite-in-bool": (mutate(19, b"\x81\x84\0\0\x60\x9f"), "INDEFINITE"),
        "reserved-in-bool": (mutate(19, b"\x81\x84\0\0\x60\x1d"), "INVALID_HEADER"),
        "tag": (mutate(13, b"\xc0\xf6"), "WRONG_TYPE"),
        "arity": (mutate(18, b"\x82\0\0"), "ARRAY_LENGTH"),
        "action-arity": (mutate(20, b"\x81\x83\0\x82\x05\0\0"), "ARRAY_LENGTH"),
        "action-tag": (mutate(20, b"\x81\x83\0\x81\x06\0"), "INVALID_DISCRIMINANT"),
        "digest-width": (mutate(9, b"\x58\x1f" + b"\0"*31), "DIGEST_LENGTH"),
        "state-digest": (mutate(11, b"\x58\x20" + b"\0"*32), "STATE_DIGEST_MISMATCH"),
        "trailing-precedes-digest": (mutate(11, b"\x58\x20" + b"\0"*32) + b"\0", "TRAILING_BYTES"),
        "version": (mutate(0, b"\x02"), "UNSUPPORTED_VERSION"),
    }
