"""W2 probe contract loading, marker derivation, and 66-byte output parsing."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

ABI_VERSION = "w2-pgagent-fiber-step-v1"
PROBE_OUTPUT_LEN = 66
MEMORY_INITIAL = b"W2INIT00"
CATEGORY_MASK_ALL = 0x0F


class ProbeContractError(ValueError):
    pass


def load_probe_contract(repo_root: Path) -> dict[str, Any]:
    path = repo_root / "v26/w2/components/probe-contract.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - evidence should expose exact fixture loading failure
        raise ProbeContractError(f"cannot load probe contract {path}: {exc}") from exc
    if doc.get("schema") != "v26-w2-probe-contract-v1":
        raise ProbeContractError(f"unsupported probe contract schema: {doc.get('schema')!r}")
    if doc.get("abi_version") != ABI_VERSION:
        raise ProbeContractError(f"probe ABI version mismatch: {doc.get('abi_version')!r}")
    return doc


def positive_component_path(repo_root: Path, contract: dict[str, Any] | None = None) -> Path:
    return repo_root / "v26/w2/components/artifacts/w2-state-probe.component.wasm"


def derive_marker8(run_id: str, case_id: str, execution_id: str, attempt: int, step_label: str) -> bytes:
    preimage = f"{run_id}|{case_id}|{execution_id}|{attempt}|{step_label}".encode("utf-8")
    return hashlib.sha256(preimage).digest()[:8]


def probe_input(marker8: bytes) -> bytes:
    if len(marker8) != 8:
        raise ProbeContractError(f"marker8 must be exactly 8 bytes, got {len(marker8)}")
    return b"\x01" + marker8


def marker_u32le(marker8: bytes) -> int:
    if len(marker8) != 8:
        raise ProbeContractError("marker8 must be exactly 8 bytes")
    return int.from_bytes(marker8[:4], "little")


def table_tag_for_marker(marker8: bytes) -> int:
    return 0x000000B1 if marker8[0] & 1 else 0x000000A1


def handle_tag_for_marker(marker8: bytes) -> int:
    return 0x000000C2 if marker8[0] & 1 else 0x000000C1


def parse_probe_output(data: bytes) -> dict[str, Any]:
    if len(data) != PROBE_OUTPUT_LEN:
        raise ProbeContractError(f"probe output length must be 66 bytes, got {len(data)}")
    if data[:4] != b"W2P1":
        raise ProbeContractError(f"probe output magic mismatch: {data[:4]!r}")
    if data[4] != 1:
        raise ProbeContractError(f"probe output version mismatch: {data[4]}")
    mask = data[5]
    parsed = {
        "magic": "W2P1",
        "version": data[4],
        "category_mask": mask,
        "categories": {
            "memory": bool(mask & 1),
            "global": bool(mask & 2),
            "table": bool(mask & 4),
            "handle": bool(mask & 8),
        },
        "memory_initial_hex": data[6:14].hex(),
        "memory_written_hex": data[14:22].hex(),
        "memory_readback_hex": data[22:30].hex(),
        "global_initial": int.from_bytes(data[30:34], "little"),
        "global_written": int.from_bytes(data[34:38], "little"),
        "global_readback": int.from_bytes(data[38:42], "little"),
        "table_initial_tag": int.from_bytes(data[42:46], "little"),
        "table_written_tag": int.from_bytes(data[46:50], "little"),
        "table_readback_tag": int.from_bytes(data[50:54], "little"),
        "handle_initial_tag": int.from_bytes(data[54:58], "little"),
        "handle_written_tag": int.from_bytes(data[58:62], "little"),
        "handle_readback_tag": int.from_bytes(data[62:66], "little"),
        "raw_hex": data.hex(),
    }
    return parsed


def expected_probe_values(marker8: bytes) -> dict[str, Any]:
    return {
        "memory_written_hex": marker8.hex(),
        "memory_readback_hex": marker8.hex(),
        "global_written": marker_u32le(marker8),
        "global_readback": marker_u32le(marker8),
        "table_written_tag": table_tag_for_marker(marker8),
        "table_readback_tag": table_tag_for_marker(marker8),
        "handle_written_tag": handle_tag_for_marker(marker8),
        "handle_readback_tag": handle_tag_for_marker(marker8),
    }


def fresh_initial_facts(parsed: dict[str, Any]) -> dict[str, Any]:
    return {
        "memory_initial_is_W2INIT00": parsed["memory_initial_hex"] == MEMORY_INITIAL.hex(),
        "global_initial_zero": parsed["global_initial"] == 0,
        "table_initial_zero": parsed["table_initial_tag"] == 0,
        "handle_initial_zero": parsed["handle_initial_tag"] == 0,
    }


def write_readback_facts(parsed: dict[str, Any], marker8: bytes) -> dict[str, Any]:
    expected = expected_probe_values(marker8)
    return {
        "memory_written_matches_marker": parsed["memory_written_hex"] == expected["memory_written_hex"],
        "memory_readback_matches_marker": parsed["memory_readback_hex"] == expected["memory_readback_hex"],
        "global_written_readback_match": parsed["global_written"] == expected["global_written"] and parsed["global_readback"] == expected["global_readback"],
        "table_written_readback_match": parsed["table_written_tag"] == expected["table_written_tag"] and parsed["table_readback_tag"] == expected["table_readback_tag"],
        "handle_written_readback_match": parsed["handle_written_tag"] == expected["handle_written_tag"] and parsed["handle_readback_tag"] == expected["handle_readback_tag"],
        "expected": expected,
    }
