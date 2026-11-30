"""Helpers to build unified-diff additions for slice tests."""
from __future__ import annotations

import difflib
import hashlib


def add_file_patch(path: str, text: str) -> str:
    lines = text.splitlines(keepends=True)
    diff = difflib.unified_diff([], lines, fromfile="/dev/null",
                                tofile=f"b/{path}", lineterm="\n")
    return "".join(diff)


def sha256(text: str | bytes) -> str:
    data = text.encode("utf-8") if isinstance(text, str) else text
    return hashlib.sha256(data).hexdigest()
