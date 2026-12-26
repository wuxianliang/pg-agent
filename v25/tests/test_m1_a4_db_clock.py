"""A4 exact entry: explicit static, one-shot lint, or complete serial batch.

Static/lint exits never attest DB/clock acceptance. Full requires a coordinator
sole-PG-owner token, all original floors, full corpora and exact negative controls.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys

ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from v25.harness.common import EvidenceStore,Unverified,assert_import_closure
from v25.harness.m1_a1_identity import require
from v25.harness.m1_a4_identity import A4Inputs
from v25.harness.m1_a4_build import A4Build,stable_reason
from v25.harness.m1_a4_contracts import source_controls,audit_detector_controls,runner_controls,require_acceptance_ready


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--static-only',action='store_true')
    mode.add_argument('--lint-only',action='store_true')
    mode.add_argument('--full',action='store_true')
    parser.add_argument('--seeds',choices=['0,1,25'],default='0,1,25')
    parser.add_argument('--prepared-cargo-home',type=Path)
    parser.add_argument('--pg-owner',choices=['A4_COORDINATOR_SOLE_PG_OWNER'])
    parser.add_argument('--evidence-dir',required=True,type=Path)
    args=parser.parse_args();store=EvidenceStore(args.evidence_dir);builder=None;compiled=False;pg=False
    try:
        inputs=A4Inputs.capture();store.write('inputs-before.json',dict(source=inputs.source,python=inputs.python))
        require(store.path.stat().st_mode&0o7777==0o700,'a4_private_runtime_mode')
        store.write('private-profile.json',dict(umask='0077',measured_runtime_mode=store.path.stat().st_mode&0o7777,
            exclusive_files=True,dirs=0o700,files=0o600,execution_mode='static' if args.static_only else 'lint' if args.lint_only else 'full'))
        document=require_acceptance_ready();source_controls(store);audit_detector_controls(store)
        if args.static_only:
            runner_controls(store)
            result=dict(status='PASS_A4_STATIC_ONLY',rust_compiled=False,rust_tests_executed=False,pg_executed=False,fixture_started=False)
        else:
            require(args.prepared_cargo_home is not None,'a4_prepared_home_required')
            if args.full:require(args.pg_owner=='A4_COORDINATOR_SOLE_PG_OWNER','a4_pg_owner_required')
            free=shutil.disk_usage(ROOT).free;minimum=3*1024**3 if args.lint_only else 2*1024**3
            store.write('disk-before.json',dict(free_bytes=free,minimum_free_bytes=minimum,lint_scratch_limit=1024**3 if args.lint_only else None))
            if free<minimum:raise Unverified('a4_start_disk_floor')
            if args.full:runner_controls(store)
            builder=A4Build(args.prepared_cargo_home.absolute(),store,inputs=inputs,lint_budget=args.lint_only)
            if args.lint_only:
                builder.lint_only();compiled=True
                result=dict(status='PASS_A4_CLIPPY_ONLY',rust_compiled=True,rust_tests_executed=False,pg_executed=False,fixture_started=False)
            else:
                identity=builder.verify_stage(document,pg_owner=args.pg_owner);compiled=True;pg=True
                result=dict(status=identity['status'],rust_compiled=True,rust_tests_executed=True,pg_executed=True,fixture_started=True)
        inputs.check();assert_import_closure(inputs.source)
        store.write('inputs-after.json',dict(source=inputs.source,python=inputs.python))
        result.update(source_aggregate=inputs.source['aggregate'],a4_acceptance=False,m1_complete=False,independent_second_batch=False,scope_review=False)
        code=0
    except Exception as error:
        import traceback
        if not store.poisoned:store.write('failure-context.json',dict(error=type(error).__name__,frames=[dict(file=f.filename,line=f.lineno,function=f.name) for f in traceback.extract_tb(error.__traceback__)]))
        code=2 if isinstance(error,Unverified) else 1
        result=dict(status='UNVERIFIED' if code==2 else 'FAIL',reason=stable_reason(error),a4_acceptance=False,m1_complete=False,
            rust_compiled=compiled,pg_executed=pg)
    finally:
        if builder is not None:builder.close()
    if not store.poisoned:store.write('result.json',result)
    print(json.dumps(result,sort_keys=True));return code


if __name__=='__main__':raise SystemExit(main())
