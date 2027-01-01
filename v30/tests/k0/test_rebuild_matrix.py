#!/usr/bin/env python3
"""Deterministic controls for the K0.7 refusal matrix reducer.

These controls consume actual retained report bodies but do not qualify their
build lineage or mark the integrated two-round rebuild complete.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
PATH=ROOT/"v30/contracts/tools/rebuild_matrix.py"
spec=importlib.util.spec_from_file_location("k07_matrix",PATH)
assert spec and spec.loader
matrix=importlib.util.module_from_spec(spec)
spec.loader.exec_module(matrix)


def read(path):
    raw=path.read_bytes().splitlines(keepends=True)[0]
    return json.loads(raw),hashlib.sha256(raw).hexdigest()


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ("engine-report","engine","frames","pg","native"):
        cli.add_argument("--"+name,type=Path,required=True)
    args=cli.parse_args()
    actual={}; hashes={}
    for name in ("engine","frames","pg","native"):
        actual[name],hashes[name]=read(getattr(args,name))
    engine,hashes["engine_report"]=read(args.engine_report)
    assert engine["status"]=="pass" and engine["build_rounds"]==2 and engine["semantic_sha256"]==hashes["engine"]
    baseline=matrix.reduce_matrix(**actual)
    assert len(baseline)==19 and set(baseline)==matrix.REQUIRED

    rejected={}
    def refusal(label,row,mutate):
        broken=copy.deepcopy(actual)
        mutate(broken)
        try:
            matrix.reduce_matrix(**broken)
        except matrix.MatrixError as exc:
            if str(exc)!=row: raise RuntimeError((label,row,str(exc))) from exc
        else:
            raise RuntimeError("unexpected matrix acceptance: "+label)
        rejected[label]=row

    for row,(case,_) in matrix.STATIC.items():
        refusal("missing_"+row,row,lambda d:d["engine"]["static"].pop(case))
    for row,(case,_) in matrix.RUNTIME.items():
        refusal("missing_"+row,row,lambda d:d["engine"]["synthetic"].pop(case))
    for row,(case,_) in matrix.FRAME.items():
        refusal("missing_"+row,row,lambda d:d["frames"]["matrix"]["rejections"].pop(case))
    refusal("missing_pg_major","pg.wrong_major",lambda d:d["pg"]["negative_prestart"].pop("wrong-major"))
    refusal("missing_extension_observation","pg.missing_extension",lambda d:d["pg"]["rounds"].pop())
    for row,family,key in (("native.invalid","product","22023"),("native.trap","fixture","22000"),("native.zero","product","0")):
        refusal("missing_"+row,row,lambda d:d["native"]["observations"][family]["sql_outcomes"].pop(key))
    refusal("missing_rollback","native.rollback",lambda d:d["native"]["observations"]["product"].pop("same_backend"))
    refusal("wall_is_not_interrupt","engine.wall",lambda d:d["engine"]["synthetic"]["wall"][1].update(typed_interrupt=False))
    refusal("fuel_is_only_late","engine.fuel",lambda d:d["engine"]["synthetic"]["fuel"][1].update(watchdog_expired=True))
    refusal("policy_fault_is_not_output_refusal","engine.output",lambda d:d["engine"]["synthetic"]["logical-output"][1].update({"class":"fault"}))
    refusal("zero_count_is_not_boolean","native.zero",lambda d:d["native"]["observations"]["product"]["sql_outcomes"].update({"0":True}))
    refusal("trap_leaks_to_product","native.trap",lambda d:d["native"]["observations"]["product"]["sql_outcomes"].update({"22000":1}))
    refusal("rollback_after_reconnect","native.rollback",lambda d:d["native"]["observations"]["fixture"].update(same_backend=False))
    refusal("different_frame_error","frame.canonical",lambda d:d["frames"]["matrix"]["rejections"]["nonshortest-u64"].update(blood="WRONG_TYPE"))
    report=dict(schema="v30-k0-7-matrix-controls-v1",status="pass",full_k0_7_pass=False,
                observed_rows=baseline,rejected_controls=rejected,input_sha256=hashes,
                matrix_sha256=hashlib.sha256(PATH.read_bytes()).hexdigest())
    print(json.dumps(report,sort_keys=True,separators=(",",":")))


if __name__=="__main__":
    main()
