#!/usr/bin/env python3
"""Compose v29/cordis/schema_v2.sql from the hand-ported base and the generated ports."""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = Path("/tmp/schema_v2_base.sql")
GEN = Path("/tmp/b3_port.sql")
OUT = ROOT / "v29/cordis/schema_v2.sql"
MANIFEST = ROOT / "v29/cordis/guarded_ddl_manifest.json"
MARK = "-- v29-migration-step-end: 0007_cordis_kernel"


def main() -> int:
    base = BASE.read_text()
    generated = GEN.read_text()
    if MARK not in base:
        raise SystemExit("base is missing the step delimiter")
    head, tail = base.split(MARK, 1)
    # The step delimiter rule requires exactly one trailing newline inside the
    # step interior, so normalise both halves before joining them.
    head = head.rstrip("\n") + "\n"
    # SQL/plpgsql bodies reference helpers created later in the same transaction;
    # body validation must be off for the bulk port to load.
    if "check_function_bodies" not in head:
        marker = "-- v29-migration-step: 0007_cordis_kernel\n"
        injected = (
            marker
            + "-- Ported helpers reference each other in any order inside this single\n"
            + "-- transaction, so creation-time body validation is disabled for the step.\n"
            + "SET LOCAL check_function_bodies = off;\n"
        )
        head = head.replace(marker, injected, 1)
    generated = generated.strip("\n") + "\n"
    # Drop generated functions that the hand-ported base already defines, and
    # drop duplicates inside the generated block, so every name appears once.
    base_names = set(re.findall(r"CREATE FUNCTION (v29_cordis\.\w+)\(", head))
    blocks = re.split(r"(?=CREATE FUNCTION )", generated)
    kept: list[str] = []
    seen: set[str] = set()
    for block in blocks:
        match = re.match(r"CREATE FUNCTION (v29_cordis\.\w+)\(", block)
        if match is None:
            kept.append(block)
            continue
        name = match.group(1)
        if name in base_names or name in seen:
            continue
        seen.add(name)
        kept.append(block)
    generated = "".join(kept)

    composed = (
        head
        + "\n-- ==== generated ports from v24/cordis (tools/port_v24_cordis.py) ====\n"
        + generated
        + MARK
        + tail
    )
    OUT.write_text(composed)

    start = composed.index("-- v29-migration-step: 0007_cordis_kernel")
    end = composed.index(MARK)
    buf = "".join(
        line
        for line in composed[start:end].splitlines(keepends=True)
        if not line.startswith("-- v29-migration-step")
    )
    functions: dict[str, str] = {}
    for match in re.finditer(r"CREATE FUNCTION (v29_cordis\.\w+)\(([^)]*)\)", buf):
        name = match.group(1)
        types = []
        for part in match.group(2).split(","):
            part = part.strip()
            if part:
                types.append(part.split()[1].lower())
        functions[name] = f"{name.split('.')[1]}({', '.join(types)})"
    manifest = json.loads(MANIFEST.read_text())
    manifest["functions"] = [{"name": n, "signature": s} for n, s in sorted(functions.items())]
    manifest["function_count"] = len(functions)
    manifest["step_sha256"] = hashlib.sha256(buf.encode()).hexdigest()
    manifest["buffer_lines"] = buf.count("\n")
    MANIFEST.write_text(json.dumps(manifest, indent=1) + "\n")
    print(json.dumps({"lines": composed.count("\n") + 1, "functions": len(functions)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
