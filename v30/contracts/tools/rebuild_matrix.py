"""Closed K0.7 refusal matrix reducer. Child gates remain execution authorities.

A matrix result is not a cold-rebuild receipt. Callers bind these observations
from gate stdout and hash-matched semantic reports in their own round ledger.
"""
from __future__ import annotations


class MatrixError(ValueError):
    pass


# Card-required rows plus observably distinct engine containment paths. Keep
# stable stage-qualified IDs; a policy fault cannot stand in for a host refusal.
STATIC = {
    "engine.import": ("wasi", "IMPORTS_FORBIDDEN"),
    "engine.abi": ("abi-drift", "ABI_MISMATCH"),
    "engine.version": ("wrong-version", "EXPORT_SET"),
    "engine.artifact_cap": ("size", "ARTIFACT_SIZE"),
}
RUNTIME = {
    "engine.fuel": ("fuel", "FUEL_EXHAUSTED"),
    "engine.wall": ("wall", "WALL_TIMEOUT"),
    "engine.memory": ("memory", "MEMORY_LIMIT"),
    "engine.table": ("table", "TABLE_LIMIT"),
    "engine.output": ("logical-output", "OUTPUT_LIMIT"),
}
FRAME = {
    "frame.canonical": ("nonshortest-u64", "NON_SHORTEST"),
    "frame.bytes": ("oversize-first", "FRAME_TOO_LARGE"),
    "frame.state": ("state-limit", "STATE_TOO_LARGE"),
    "frame.offers": ("offer-limit", "TOO_MANY_OFFERS"),
}
REQUIRED = frozenset((*STATIC, *RUNTIME, *FRAME, "pg.wrong_major", "pg.missing_extension",
                      "native.invalid", "native.trap", "native.zero", "native.rollback"))


def need(ok, key):
    if not ok:
        raise MatrixError(key)


def count(mapping, key):
    n = mapping[key]
    return type(n) is int and n > 0


def reduce_matrix(*, engine, frames, pg, native):
    """Return exact observations or fail closed with the absent/wrong row ID."""
    out = {}

    def add(row, check):
        try:
            value = check()
        except (KeyError, IndexError, TypeError, AttributeError, ValueError) as exc:
            raise MatrixError(row) from exc
        need(type(value) is str and bool(value), row)
        out[row] = value

    def static(case, code):
        item = engine["static"][case]
        need(item["admitted"] is False and item["code"] == code, case)
        if case == "wasi":
            need(item["surface"]["imports"] == ["wasi:cli/exit@0.2.0"], case)
        return code

    def runtime(case, code):
        header, observation, *after = engine["synthetic"][case]
        need(header["admitted"] is True and observation["class"] == "refusal" and
             observation["call_started"] is True and observation["code"] == code and
             bool(after) and all(row["class"] == "selection" for row in after), case)
        if case == "wall":
            need(observation["watchdog_expired"] is True and observation["typed_interrupt"] is True, case)
        if case == "fuel":
            need(observation["watchdog_expired"] is False and observation["typed_interrupt"] is False, case)
        return code

    def frame(case, code):
        row = frames["matrix"]["rejections"][case]
        need(frames["status"] == "pass" and row["phase"] == "decode" and row["python"] == row["blood"] == code, case)
        return code

    def wrong_major():
        need(pg["status"] == "pass" and pg["negative_prestart"]["wrong-major"] == "PGDATA_MAJOR_MISMATCH", "major")
        return "PGDATA_MAJOR_MISMATCH"

    def missing_extension():
        need(pg["status"] == "pass" and len(pg["rounds"]) == 2 and
             all(r["reason"] == "EXTENSION_MISSING" and r["runtime_admission"] == "DENIED" and
                 r["runtime_probe"] == "not_run" for r in pg["rounds"]), "extension")
        return "EXTENSION_MISSING"

    def native_outcome(family, key):
        need(native["status"] == "pass" and native["rounds"] == 2 and
             count(native["observations"][family]["sql_outcomes"],key),family)
        if key == "22000":
            need(native["observations"]["fixture"]["fixture_enabled"] is True and
                 native["observations"]["product"]["fixture_enabled"] is False and
                 "22000" not in native["observations"]["product"]["sql_outcomes"],"fixture_only")
        return key

    def rollback():
        obs=native["observations"]
        need(native["status"] == "pass" and obs["cleanup_verified"] is True and
             all(obs[k]["same_backend"] is True and obs[k]["outer_rollback"] is True and
                 type(obs[k]["savepoint_rounds"]) is int and obs[k]["savepoint_rounds"] >= 30 for k in ("product","fixture")),"rollback")
        return "SAME_BACKEND_CONTINUES"

    for key,(case,code) in STATIC.items(): add(key,lambda:static(case,code))
    for key,(case,code) in RUNTIME.items(): add(key,lambda:runtime(case,code))
    for key,(case,code) in FRAME.items(): add(key,lambda:frame(case,code))
    add("pg.wrong_major",wrong_major)
    add("pg.missing_extension",missing_extension)
    add("native.invalid",lambda:native_outcome("product","22023"))
    add("native.trap",lambda:native_outcome("fixture","22000"))
    add("native.zero",lambda:native_outcome("product","0"))
    add("native.rollback",rollback)
    need(set(out)==REQUIRED,"MATRIX_SET")
    return out
