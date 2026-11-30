"""Minimal, deterministic Overview projection (blueprint §7.1)."""
from __future__ import annotations

from typing import Any

from ..domain.canonical import content_hash
from ..domain.errors import CogcodeError, ErrorCode

__all__ = ["render_overview", "overview_hash"]


def render_overview(content: dict[str, Any], *, max_nodes: int = 64) -> str:
    nodes = content.get("nodes") or []
    if not isinstance(nodes, list):
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "cognition nodes must be a list", path="$.nodes")
    if len(nodes) > max_nodes:
        raise CogcodeError(
            ErrorCode.OUTPUT_TOO_LARGE,
            f"overview is capped at {max_nodes} nodes", path="$.nodes",
        )
    lines = ["# Cognition Overview", ""]
    for node in sorted(nodes, key=lambda item: item.get("concept_key", "")):
        lines.append(f"- {node.get('concept_key')} ({node.get('kind')}): "
                     f"{node.get('title')}")
        lines.append(f"  {node.get('responsibility')}")
        contract = node.get("public_contract") or {}
        if contract:
            inputs = ", ".join(contract.get("inputs") or [])
            lines.append(f"  contract: ({inputs}) -> {contract.get('output')}"
                         f"; deterministic={contract.get('deterministic')}")
        for constraint in node.get("constraints") or []:
            lines.append(f"  constraint: {constraint}")
    strong = [edge for edge in content.get("edges") or []
              if edge.get("strength") == "strong"]
    if strong:
        lines.append("")
        lines.append("## Strong relations")
        for edge in sorted(strong, key=lambda item: (item.get("to"),
                                                     item.get("from"))):
            lines.append(f"- {edge.get('from')} -[{edge.get('kind')}]-> "
                         f"{edge.get('to')} ({edge.get('reason')})")
    return "\n".join(lines) + "\n"


def overview_hash(content: dict[str, Any]) -> str:
    """Hash the overview text, not the source content."""
    from ..domain.canonical import sha256_hex
    return sha256_hex(render_overview(content).encode("utf-8"))
