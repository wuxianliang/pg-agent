"""cogcode: deterministic cognition -> SkeletonIR -> code -> AST core.

The package follows the P0/P1 blueprint in
``docs/plans/cogcode-p0-p1-2026-11-30.md``.  Modules keep the dependency
direction ``domain`` (no infrastructure) -> services -> adapters; see the
plan for the boundary rules.
"""
from __future__ import annotations

__version__ = "0.1.0"
