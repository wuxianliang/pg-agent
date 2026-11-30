"""U-CAN: canonical JSON, content hash, identity helpers."""
from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.domain.canonical import (  # noqa: E402
    CanonicalError, canonical_bytes, canonical_json, content_hash, strip_keys,
)
from cogcode.domain.fourstate import (  # noqa: E402
    FourState, OverallStatus, merge_states, overall_status,
)
from cogcode.domain.ids import (  # noqa: E402
    node_key, semantic_key, symbol_key, validate_relative_path,
)
from tests.support.check import (  # noqa: E402
    case, check, equal, main, raises,
)


def test_canonical_form() -> None:
    value = {"b": [1, 2.5, True, None], "a": "é\n"}
    equal(canonical_json(value), '{"a":"é\\n","b":[1,2.5,true,null]}')
    equal(canonical_bytes(value).decode("utf-8"), canonical_json(value))
    # Key order in the input does not change the bytes.
    equal(canonical_json({"a": 1, "b": 2}), canonical_json({"b": 2, "a": 1}))
    # Compact separators: no spaces after ':' or ','.
    check(" " not in canonical_json({"a": [1, 2], "b": {"c": 3}}))
    # Unicode is emitted as UTF-8, not \u escapes.
    check("é" in canonical_json("é"))


def test_rejects() -> None:
    raises(CanonicalError, lambda: canonical_json(float("nan")), "NaN")
    raises(CanonicalError, lambda: canonical_json(math.inf), "Infinity")
    raises(CanonicalError, lambda: canonical_json({1: "a"}), "non-string key")
    raises(CanonicalError, lambda: canonical_json(b"x"), "bytes")
    raises(CanonicalError, lambda: canonical_json({1, 2}), "set")
    raises(CanonicalError, lambda: canonical_json(object()), "object")
    raises(CanonicalError, lambda: canonical_json({"a": [1, float("nan")]}),
           "nested NaN")


def test_hash() -> None:
    import hashlib
    expected = hashlib.sha256(b'{"a":1}').hexdigest()
    equal(content_hash({"a": 1}), expected)
    equal(content_hash({"a": 1}), content_hash({"a": 1}))
    check(content_hash({"a": 1}) != content_hash({"a": 2}))
    equal(strip_keys({"a": 1, "b": {"a": 2, "c": 3}}, {"a"}),
          {"b": {"c": 3}})


def test_fourstate() -> None:
    equal(merge_states([]), FourState.NOT_APPLICABLE)
    equal(merge_states(["pass", "pass"]), FourState.PASS)
    equal(merge_states(["pass", "fail"]), FourState.FAIL)
    equal(merge_states(["pass", "unknown"]), FourState.UNKNOWN)
    equal(merge_states(["not_applicable", "not_applicable"]),
          FourState.NOT_APPLICABLE)
    equal(merge_states(["pass", "not_applicable"]), FourState.UNKNOWN)
    equal(overall_status("pass", "pass"), OverallStatus.PASS)
    equal(overall_status("pass", "not_applicable"), OverallStatus.STRUCTURE_ONLY)
    equal(overall_status("fail", "pass"), OverallStatus.FAIL)
    equal(overall_status("pass", "unknown"), OverallStatus.UNKNOWN)
    equal(overall_status("not_applicable", "pass"), OverallStatus.NOT_ALIGNED)


def test_identities() -> None:
    equal(symbol_key("m", "f", "function"), "m:f:function")
    equal(semantic_key("m", "f", "function"), "m:f:function")
    equal(semantic_key("m", "f", "function", 2), "m:f:function:2")
    hex64 = "a" * 64
    equal(node_key(hex64, "function_definition", 1, 2, 0),
          node_key(hex64, "function_definition", 1, 2, 0))
    check(node_key(hex64, "function_definition", 1, 2, 0)
          != node_key(hex64, "function_definition", 1, 2, 1))
    raises(ValueError, lambda: node_key("A" * 64, "x", 0, 1, 0), "uppercase hex")
    for bad in ("/x", "a/../b", "a\\b", "a//b", "a/./b", ".git/x", ""):
        raises(ValueError, lambda bad=bad: validate_relative_path(bad), bad)
    equal(validate_relative_path("src/a.py"), "src/a.py")


def main_entry() -> None:
    case("canonical_form", test_canonical_form)
    case("canonical_rejects", test_rejects)
    case("content_hash", test_hash)
    case("fourstate", test_fourstate)
    case("identities", test_identities)
    main("U-CAN canonical/identity")


if __name__ == "__main__":
    main_entry()
