#!/usr/bin/env python3
"""WP4 subset of the wasm executor gate: success path and budget negatives.

Firewall, cancel, and FATAL coverage stays in WP5.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_g5_executor_budget import main  # noqa: E402


if __name__ == "__main__":
    sys.exit(main())
