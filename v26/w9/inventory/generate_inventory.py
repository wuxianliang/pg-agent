#!/usr/bin/env python3
"""Generate the W9 Lane A offline baseline inventory and source pins.

Default invocation from the repository root:

    python3 v26/w9/inventory/generate_inventory.py

Writes only under v26/w9/inventory/generated/ by default.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from inventorylib import build_inventory, build_source_pins, write_json


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate W9 Lane A offline inventory/source-pin baseline")
    parser.add_argument(
        "--repo-root",
        default=None,
        help="repository root; defaults to the nearest ancestor containing v26/ and docs/",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="output directory; default <repo>/v26/w9/inventory/generated",
    )
    return parser.parse_args()


def find_repo_root() -> Path:
    here = Path(__file__).resolve()
    for candidate in (Path.cwd(), *here.parents):
        if (candidate / "v26").is_dir() and (candidate / "docs").is_dir():
            return candidate
    raise SystemExit("could not locate repository root containing v26/ and docs/")


def main() -> int:
    args = parse_args()
    repo_root = Path(args.repo_root).resolve() if args.repo_root else find_repo_root()
    output_dir = Path(args.output_dir).resolve() if args.output_dir else repo_root / "v26" / "w9" / "inventory" / "generated"
    inventory = build_inventory(repo_root)
    pins = build_source_pins(inventory)
    inventory_path = output_dir / "baseline-inventory.json"
    pins_path = output_dir / "baseline-source-pins.json"
    write_json(inventory_path, inventory)
    write_json(pins_path, pins)
    counts = inventory["counts"]
    print(f"wrote {inventory_path.relative_to(repo_root).as_posix()}")
    print(f"wrote {pins_path.relative_to(repo_root).as_posix()}")
    print(
        "entries={artifact_entries_total} hashed_files={hashed_files} missing={missing_entries} "
        "unreadable={unreadable_entries} unstable={unstable_entries} excluded={excluded_non_evidentiary_entries}".format(
            **counts
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
