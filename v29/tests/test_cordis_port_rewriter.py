#!/usr/bin/env python3
"""Focused regressions for the deterministic v24-to-v29 Cordis rewriter."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.port_v24_cordis import (  # noqa: E402
    load_functions,
    order_selected,
    rewrite_function,
    strongly_connected_components,
)

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def test_ensure_emission_missing_union() -> None:
    rewritten = rewrite_function(load_functions()["ensure_emission_missing"]["body"], "ensure_emission_missing")
    check(not rewritten.diagnostics, f"no rewriter diagnostics: {rewritten.diagnostics}")
    check("SELECT p.effect_id FROM v29_cordis.effects p" in rewritten.text,
          "both UNION arms project the v29 physical effect_id")
    check(rewritten.text.count("SELECT p.effect_id FROM v29_cordis.effects p") == 2,
          "each UNION arm is rewritten")
    check("rq.effect_id=par.effect_id" in rewritten.text, "derived request join uses par.effect_id")
    check("IS DISTINCT FROM par.effect_id::text" in rewritten.text,
          "derived response comparison uses par.effect_id")
    check("par.id" not in rewritten.text, "no stale par.id remains")


def test_union_requires_consistent_projection() -> None:
    source = """CREATE FUNCTION v24_cordis.probe() RETURNS boolean
LANGUAGE sql STABLE AS $$
 SELECT EXISTS (
  SELECT 1 FROM (
   SELECT p.id FROM v24_cordis.effects p
   UNION
   SELECT p.id FROM v24_cordis.effects p WHERE false
  ) par LEFT JOIN v24_cordis.requests rq ON rq.effect_id=par.id
 )
$$;"""
    check("rq.effect_id=par.effect_id" in rewrite_function(source, "probe").text,
          "consistent UNION projection is renamed")
    mixed = source.replace("UNION\n   SELECT p.id FROM v24_cordis.effects p WHERE false",
                           "UNION\n   SELECT p.fiber_id FROM v24_cordis.effects p WHERE false")
    check("rq.effect_id=par.effect_id" not in rewrite_function(mixed, "probe").text,
          "mixed UNION projection is not guessed")


def test_dependency_diagnostics_are_real_sccs() -> None:
    defs = load_functions()
    names = (ROOT / "tools/cordis_v2_ports.txt").read_text().splitlines()
    ordered, notes = order_selected(defs, names)
    check(len(ordered) == len(names) and set(ordered) == set(names), "all selected functions ordered")
    check(notes == ["PL/pgSQL dependency SCC ['ensure_branch', 'reconcile_branch']"],
          f"only the exact real residual SCC is reported: {notes}")
    check(strongly_connected_components({"a", "b", "c"}, {"a": {"b"}, "b": {"a"}, "c": set()})
          == [["a", "b"], ["c"]], "Tarjan SCC decomposition is deterministic")


def main() -> int:
    test_ensure_emission_missing_union()
    test_union_requires_consistent_projection()
    test_dependency_diagnostics_are_real_sccs()
    print(f"cordis_port_rewriter=pass cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
