#!/usr/bin/env python3
"""Independent oracle for the v26 W6 spike body semantics.

This module implements only the prose semantics in the frozen W6 plan.  It is
stdlib-only, does not import or execute host/body/harness implementation
artifacts, and never invokes the Rust validator.  Registry and corpus input
bytes may be read only for coordinate verification and machine-readable
reporting.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

SCHEMA_VERSION = "w6-oracle-result-v1"
SELF_TEST_SCHEMA_VERSION = "w6-oracle-self-test-v1"
EMPTY_ERROR = "empty input"
TRAP_INPUT_LIMIT_BYTES = 16 * 1024 * 1024
TRAP_VARIANT = "unreachable"
MARKERS = {
    "c17": b"C17\x00",
    "cpp20": b"CPP\x00",
}
MARKER_HEX = {name: value.hex() for name, value in MARKERS.items()}


@dataclass(frozen=True)
class OracleEvaluation:
    kind: str
    input_bytes: int
    frontend: str
    output: Optional[bytes] = None
    lines: Optional[int] = None
    total: Optional[int] = None
    max: Optional[int] = None
    error_string: Optional[str] = None
    trap_variant: Optional[str] = None
    canonical_realloc_entered: Optional[bool] = None
    step_entered: Optional[bool] = None


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def split_segments(data: bytes) -> list[bytes]:
    """Split on byte 0x0a and discard exactly one final empty segment."""
    segments = data.split(b"\x0a")
    if data.endswith(b"\x0a"):
        segments = segments[:-1]
    return segments


def evaluate_bytes(data: bytes, frontend: str) -> OracleEvaluation:
    """Evaluate the W6-defined deterministic body semantics for input bytes."""
    if frontend not in MARKERS:
        raise ValueError(f"frontend must be one of {sorted(MARKERS)}")
    if len(data) == 0:
        return OracleEvaluation(
            kind="err",
            input_bytes=0,
            frontend=frontend,
            error_string=EMPTY_ERROR,
        )
    if len(data) > TRAP_INPUT_LIMIT_BYTES:
        return OracleEvaluation(
            kind="trap",
            input_bytes=len(data),
            frontend=frontend,
            trap_variant=TRAP_VARIANT,
            canonical_realloc_entered=True,
            step_entered=False,
        )

    segments = split_segments(data)
    lengths = [len(segment) for segment in segments]
    lines = len(segments)
    total = sum(lengths)
    maximum = max(lengths) if lengths else 0
    stats = lines.to_bytes(4, "little") + total.to_bytes(4, "little") + maximum.to_bytes(4, "little")
    transformed = bytes((byte + 1) % 256 for byte in data)
    output = MARKERS[frontend] + stats + transformed
    if len(output) != 16 + len(data):
        raise AssertionError("oracle output length invariant violated")
    return OracleEvaluation(
        kind="ok",
        input_bytes=len(data),
        frontend=frontend,
        output=output,
        lines=lines,
        total=total,
        max=maximum,
    )


def evaluation_json(
    evaluation: OracleEvaluation,
    *,
    include_output_hex: bool = False,
    input_sha256: Optional[str] = None,
    case_id: Optional[str] = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "kind": evaluation.kind,
        "frontend": evaluation.frontend,
        "input_length_bytes": evaluation.input_bytes,
    }
    if input_sha256 is not None:
        result["input_sha256"] = input_sha256
    if evaluation.kind == "ok":
        assert evaluation.output is not None
        result.update(
            {
                "marker_hex": MARKER_HEX[evaluation.frontend],
                "lines": evaluation.lines,
                "total": evaluation.total,
                "max": evaluation.max,
                "output_length_bytes": len(evaluation.output),
                "output_sha256": sha256_hex(evaluation.output),
            }
        )
        if include_output_hex:
            result["output_hex"] = evaluation.output.hex()
    elif evaluation.kind == "err":
        assert evaluation.error_string is not None
        result.update(
            {
                "error_string": evaluation.error_string,
                "error_sha256": sha256_hex(evaluation.error_string.encode("utf-8")),
            }
        )
    elif evaluation.kind == "trap":
        result.update(
            {
                "trap_variant": evaluation.trap_variant,
                "canonical_realloc_entered": evaluation.canonical_realloc_entered,
                "step_entered": evaluation.step_entered,
                "must_not_be_classified_as": "err",
            }
        )
    else:  # defensive invariant; evaluate_bytes only creates the three kinds above
        raise ValueError(f"unknown oracle kind {evaluation.kind}")
    return result


def compare_exact(data: bytes, observed: bytes, frontend: str) -> dict[str, Any]:
    evaluation = evaluate_bytes(data, frontend)
    if evaluation.kind != "ok" or evaluation.output is None:
        return {
            "schema_version": "w6-oracle-comparison-v1",
            "comparison": "not-run",
            "reason": f"oracle kind is {evaluation.kind}, not ok",
            "expected_kind": evaluation.kind,
            "observed_sha256": sha256_hex(observed),
        }
    expected = evaluation.output
    first_mismatch: Optional[int] = None
    for index, (left, right) in enumerate(zip(expected, observed)):
        if left != right:
            first_mismatch = index
            break
    if first_mismatch is None and len(expected) != len(observed):
        first_mismatch = min(len(expected), len(observed))
    return {
        "schema_version": "w6-oracle-comparison-v1",
        "comparison": "exact" if expected == observed else "mismatch",
        "expected_sha256": sha256_hex(expected),
        "observed_sha256": sha256_hex(observed),
        "expected_length_bytes": len(expected),
        "observed_length_bytes": len(observed),
        "first_mismatch_offset": first_mismatch,
    }


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def corpus_case(registry: dict[str, Any], case_id: str) -> dict[str, Any]:
    for case in registry.get("corpus", {}).get("cases", []):
        if case.get("case_id") == case_id:
            return case
    raise KeyError(f"corpus case {case_id} is absent from registry")


def corpus_input_path(corpus_root: Path, case_id: str) -> Path:
    return corpus_root / "inputs" / f"{case_id}.bin"


def expected_for_case(
    registry_path: Path,
    corpus_root: Path,
    case_id: str,
    frontend: str,
    *,
    include_output_hex: bool = False,
) -> dict[str, Any]:
    registry = load_json(registry_path)
    case = corpus_case(registry, case_id)
    path = corpus_input_path(corpus_root, case_id)
    data = path.read_bytes()
    input_sha = sha256_hex(data)
    evaluation = evaluate_bytes(data, frontend)
    result = evaluation_json(
        evaluation,
        include_output_hex=include_output_hex,
        input_sha256=input_sha,
        case_id=case_id,
    )
    result["registry_verification"] = verify_case_against_registry(case, evaluation, input_sha)
    return result


def verify_case_against_registry(
    case: dict[str, Any], evaluation: OracleEvaluation, input_sha256: str
) -> dict[str, Any]:
    expected = case.get("expected", {})
    checks: dict[str, Any] = {
        "input_sha256_matches_registry": input_sha256 == case.get("input_sha256"),
        "input_length_matches_registry": evaluation.input_bytes == case.get("input_length_bytes"),
        "kind_matches_registry": evaluation.kind == expected.get("kind"),
    }
    if evaluation.kind == "ok":
        assert evaluation.output is not None
        marker = expected.get("markers", {}).get(evaluation.frontend, {})
        checks.update(
            {
                "lines_matches_registry": evaluation.lines == expected.get("lines"),
                "total_matches_registry": evaluation.total == expected.get("total"),
                "max_matches_registry": evaluation.max == expected.get("max"),
                "output_length_matches_registry": len(evaluation.output) == expected.get("output_length_bytes"),
                "marker_matches_registry": MARKER_HEX[evaluation.frontend] == marker.get("marker_hex"),
                "output_sha256_matches_registry": sha256_hex(evaluation.output) == marker.get("output_sha256"),
            }
        )
    elif evaluation.kind == "err":
        checks["error_string_matches_registry"] = evaluation.error_string == expected.get("error_string")
    elif evaluation.kind == "trap":
        checks.update(
            {
                "trap_variant_matches_registry": evaluation.trap_variant == expected.get("trap_variant"),
                "canonical_realloc_entered_matches_registry": evaluation.canonical_realloc_entered
                == expected.get("canonical_realloc_entered"),
                "step_entered_matches_registry": evaluation.step_entered == expected.get("step_entered"),
            }
        )
    checks["all_match"] = all(value for key, value in checks.items() if key != "all_match")
    return checks


def self_test(registry_path: Optional[Path] = None) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def record(name: str, passed: bool, detail: Any = None) -> None:
        checks.append({"name": name, "pass": bool(passed), "detail": detail})

    empty = evaluate_bytes(b"", "c17")
    record(
        "empty exact error",
        empty.kind == "err" and empty.error_string == EMPTY_ERROR,
        {"kind": empty.kind, "error_string": empty.error_string},
    )

    newline = evaluate_bytes(b"\n", "c17")
    record(
        "single newline final-empty rule",
        newline.kind == "ok" and (newline.lines, newline.total, newline.max) == (1, 0, 0),
        {"lines": newline.lines, "total": newline.total, "max": newline.max},
    )

    double_newline = evaluate_bytes(b"\n\n", "c17")
    record(
        "double newline internal empty segment counts",
        double_newline.kind == "ok" and (double_newline.lines, double_newline.total, double_newline.max) == (2, 0, 0),
        {"lines": double_newline.lines, "total": double_newline.total, "max": double_newline.max},
    )

    edge = evaluate_bytes(b"\na\n\nb\n\n", "c17")
    record(
        "line-splitting edge case",
        edge.kind == "ok" and (edge.lines, edge.total, edge.max) == (5, 2, 1),
        {"lines": edge.lines, "total": edge.total, "max": edge.max},
    )

    utf8 = evaluate_bytes("你好\n世界\nx".encode("utf-8"), "c17")
    record(
        "byte-length UTF-8 statistics",
        utf8.kind == "ok" and (utf8.lines, utf8.total, utf8.max) == (3, 13, 6),
        {"lines": utf8.lines, "total": utf8.total, "max": utf8.max},
    )

    wrap = evaluate_bytes(bytes([0x00, 0xFF, 0x41, 0x0A, 0xFF, 0x00]), "c17")
    wrap_tail = wrap.output[16:] if wrap.output is not None else b""
    record(
        "plus-one modulo 256 wraparound",
        wrap.kind == "ok" and wrap_tail == bytes([0x01, 0x00, 0x42, 0x0B, 0x00, 0x01]),
        {"transformed_hex": wrap_tail.hex()},
    )

    sanity_input = b"hello\nworld wide\nx"
    sanity = evaluate_bytes(sanity_input, "c17")
    record(
        "oracle sanity vector",
        sanity.kind == "ok"
        and (sanity.lines, sanity.total, sanity.max) == (3, 16, 10)
        and sha256_hex(sanity_input) == "1b3f078d3255dd146e2d350a9ca666ffe6e9bcb7bb6dd855ebf13107e257c197",
        {"lines": sanity.lines, "total": sanity.total, "max": sanity.max, "input_sha256": sha256_hex(sanity_input)},
    )

    c16a = evaluate_bytes(b"alpha\nbeta\n", "c17")
    c16b = evaluate_bytes(b"beta\nalpha\n", "c17")
    record(
        "C16 order sensitivity",
        c16a.output is not None and c16b.output is not None and c16a.output != c16b.output,
        {
            "c16a_sha256": sha256_hex(c16a.output or b""),
            "c16b_sha256": sha256_hex(c16b.output or b""),
        },
    )

    c17_input = b"\x00" * (TRAP_INPUT_LIMIT_BYTES + 1)
    trap = evaluate_bytes(c17_input, "c17")
    record(
        "C17 trap expectation",
        trap.kind == "trap"
        and trap.trap_variant == TRAP_VARIANT
        and trap.canonical_realloc_entered is True
        and trap.step_entered is False,
        {
            "kind": trap.kind,
            "trap_variant": trap.trap_variant,
            "canonical_realloc_entered": trap.canonical_realloc_entered,
            "step_entered": trap.step_entered,
        },
    )

    for frontend, expected_prefix in MARKERS.items():
        marker_eval = evaluate_bytes(b"abc", frontend)
        record(
            f"{frontend} exact marker and output length",
            marker_eval.output is not None
            and marker_eval.output[:4] == expected_prefix
            and len(marker_eval.output) == 19,
            {"marker_hex": (marker_eval.output or b"")[:4].hex(), "length": len(marker_eval.output or b"")},
        )

    if registry_path is not None and registry_path.exists():
        registry = load_json(registry_path)
        sanity = registry.get("corpus", {}).get("oracle_sanity_vector", {})
        record(
            "registry sanity coordinate agreement",
            sanity.get("lines") == 3
            and sanity.get("total") == 16
            and sanity.get("max") == 10
            and sanity.get("input_sha256") == "1b3f078d3255dd146e2d350a9ca666ffe6e9bcb7bb6dd855ebf13107e257c197",
            sanity,
        )

    passed = all(check["pass"] for check in checks)
    return {
        "schema_version": SELF_TEST_SCHEMA_VERSION,
        "result": "pass" if passed else "fail",
        "checks": checks,
    }


def print_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="independent v26 W6 oracle")
    sub = parser.add_subparsers(dest="command", required=True)

    p_self = sub.add_parser("self-test", help="run oracle self-test")
    p_self.add_argument("--registry", type=Path, default=None, help="optional frozen registry for coordinate checks")

    p_eval = sub.add_parser("evaluate", help="evaluate input bytes")
    p_eval.add_argument("--input", type=Path, required=True)
    p_eval.add_argument("--frontend", choices=sorted(MARKERS), required=True)
    p_eval.add_argument("--case-id", default=None)
    p_eval.add_argument("--include-output-hex", action="store_true")

    p_expected = sub.add_parser("expected", help="evaluate a frozen corpus case")
    p_expected.add_argument("--registry", type=Path, required=True)
    p_expected.add_argument("--corpus-root", type=Path, required=True)
    p_expected.add_argument("--case-id", required=True)
    p_expected.add_argument("--frontend", choices=sorted(MARKERS), required=True)
    p_expected.add_argument("--include-output-hex", action="store_true")

    p_compare = sub.add_parser("compare", help="compare observed exact bytes for an input")
    p_compare.add_argument("--input", type=Path, required=True)
    p_compare.add_argument("--observed", type=Path, required=True)
    p_compare.add_argument("--frontend", choices=sorted(MARKERS), required=True)
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "self-test":
            result = self_test(args.registry)
            print_json(result)
            return 0 if result["result"] == "pass" else 1
        if args.command == "evaluate":
            data = args.input.read_bytes()
            evaluation = evaluate_bytes(data, args.frontend)
            print_json(
                evaluation_json(
                    evaluation,
                    include_output_hex=args.include_output_hex,
                    input_sha256=sha256_hex(data),
                    case_id=args.case_id,
                )
            )
            return 0
        if args.command == "expected":
            print_json(
                expected_for_case(
                    args.registry,
                    args.corpus_root,
                    args.case_id,
                    args.frontend,
                    include_output_hex=args.include_output_hex,
                )
            )
            return 0
        if args.command == "compare":
            print_json(compare_exact(args.input.read_bytes(), args.observed.read_bytes(), args.frontend))
            return 0
    except (OSError, ValueError, KeyError, AssertionError) as exc:
        print_json({"schema_version": SCHEMA_VERSION, "error": str(exc)})
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
