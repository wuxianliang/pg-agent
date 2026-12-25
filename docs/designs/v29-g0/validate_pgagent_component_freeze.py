#!/usr/bin/env python3
"""Validate the V29 G0 pgagent:component declaration-carrier scoped freeze.

Standalone (stdlib only). Does not import, invoke or modify
validate_g0_artifacts.py, the root G0 freeze index, or any artifact.

Checks:
  * the scoped freeze index exists;
  * its artifact table has exactly the expected number of well-formed rows
    (existing relative path + 64 lowercase hex SHA-256);
  * every listed artifact exists;
  * each artifact's exact bytes hash to the digest recorded in the index;
  * the index does not list itself.

Exit 0 on pass, non-zero with printed reasons on any failure.
"""

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
INDEX_REL = "docs/reviews/v29-g0-pgagent-component-declaration-freeze.md"
EXPECTED_ARTIFACTS = 4

ROW_RE = re.compile(
    r"^\|\s*`(?P<path>[^`]+)`\s*\|\s*`(?P<digest>[0-9a-f]{64})`\s*\|\s*"
    r"(?P<status>[^|]+?)\s*\|\s*$"
)
EXPECTED_STATUS = "frozen-v1"


def fail(reasons: list[str]) -> int:
    for reason in reasons:
        print(f"failure={reason}")
    print(
        "pgagent_component_freeze=fail "
        f"artifacts={EXPECTED_ARTIFACTS} index={INDEX_REL}"
    )
    return 1


def main() -> int:
    index_path = ROOT / INDEX_REL
    if not index_path.is_file():
        return fail([f"index_missing:{INDEX_REL}"])

    try:
        text = index_path.read_text(encoding="utf-8")
    except OSError as exc:
        return fail([f"index_unreadable:{INDEX_REL}:{exc}"])

    rows: list[tuple[str, str, str]] = []
    reasons: list[str] = []
    in_table = False
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            in_table = False
            continue
        if re.match(r"^\|\s*artifact\s*\|", stripped):
            in_table = True
            continue
        if not in_table:
            continue
        if set(stripped) <= {"|", "-", " ", ":"}:
            continue
        match = ROW_RE.match(stripped)
        if not match:
            reasons.append(f"malformed_row:{stripped[:120]}")
            continue
        rows.append((match["path"], match["digest"], match["status"].strip()))

    if reasons:
        return fail(reasons)

    if len(rows) != EXPECTED_ARTIFACTS:
        reasons.append(
            f"row_count:{len(rows)} expected={EXPECTED_ARTIFACTS}"
        )

    seen: set[str] = set()
    for path, digest, status in rows:
        if path == INDEX_REL:
            reasons.append(f"self_index:{path}")
            continue
        if path in seen:
            reasons.append(f"duplicate_row:{path}")
            continue
        seen.add(path)
        if path.startswith("/") or ".." in Path(path).parts:
            reasons.append(f"invalid_path:{path}")
            continue
        if status != EXPECTED_STATUS:
            reasons.append(f"unexpected_status:{path}:{status}")
        artifact = ROOT / path
        if not artifact.is_file():
            reasons.append(f"artifact_missing:{path}")
            continue
        actual = hashlib.sha256(artifact.read_bytes()).hexdigest()
        if actual != digest:
            reasons.append(
                f"digest_mismatch:{path}:expected={digest}:actual={actual}"
            )

    if reasons:
        return fail(reasons)

    print(
        f"pgagent_component_freeze=pass artifacts={len(rows)} index={INDEX_REL}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
