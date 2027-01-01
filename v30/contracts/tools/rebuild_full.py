#!/usr/bin/env python3
"""K0.7 from-zero coordinator. Uses only fresh task-owned outputs per round."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys

import rebuild as cold
import rebuild_engine as engine_build
import rebuild_matrix as matrix

ROOT=cold.ROOT
GATES=ROOT/'v30/tests/k0'
NOT_RUN=['self_host_fixed_point','full_extension_distribution','instance_reuse','recovery','k1']
GIB=1024**3


def check_round_capacity(evidence, scratch):
    cold.need(shutil.disk_usage(evidence).free>=18*GIB,'INTEGRATED_CAPACITY')
    # When a future checkout is on another volume, Rust's build workspace and
    # PGDATA still live under /private/tmp. Never count those bytes twice on a
    # single volume or let the output-volume measurement stand in for scratch.
    if evidence.stat().st_dev!=scratch.stat().st_dev:
        cold.need(shutil.disk_usage(scratch).free>=14*GIB,'INTEGRATED_SCRATCH_CAPACITY')


def check_start_capacity(evidence, scratch):
    # Round one is retained: add its conservative 8 GiB allowance to the
    # round-two threshold rather than betting on midway reclamation.
    cold.need(shutil.disk_usage(evidence).free>=26*GIB,'INTEGRATED_CAPACITY')
    if evidence.stat().st_dev!=scratch.stat().st_dev:
        cold.need(shutil.disk_usage(scratch).free>=18*GIB,'INTEGRATED_SCRATCH_CAPACITY')


def rustup_root(rustc, cargo):
    # Exact toolchain binaries, not ~/.cargo/bin rustup aliases.
    cold.need(len(rustc.parents)>=4 and cargo==rustc.with_name('cargo') and rustc.name=='rustc' and
              rustc.parent.name=='bin' and rustc.parents[2].name=='toolchains','RUST_TOOLCHAIN_LAYOUT')
    return rustc.parents[3]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def strict_report(raw, name):
    def unique(pairs):
        result={}
        for key,value in pairs:
            cold.need(key not in result,name+'_DUPLICATE_FIELD')
            result[key]=value
        return result
    try:
        value=json.loads(raw,object_pairs_hook=unique)
    except (ValueError,UnicodeError):
        raise cold.Refusal(name+'_INVALID_REPORT') from None
    cold.need(isinstance(value,dict),name+'_INVALID_REPORT')
    return value


def read_stage(raw, name, schema):
    value=strict_report(raw,name)
    cold.need(value.get('status')=='pass' and value.get('schema')==schema,name+'_REFUSED')
    return value


def fresh_product(parent):
    # Do not infer a product from a substring in stdout or a private stderr locator.
    dirs=list(parent.iterdir())
    cold.need(len(dirs)==1 and dirs[0].is_dir() and dirs[0].resolve()==dirs[0],"STAGE_PRODUCT_SET")
    return dirs[0]


def all_inputs(args):
    lock,rows=cold.contract_inputs(ROOT)
    for p in (args.source,args.seed,args.seed_archive,args.pgembed_source,args.vendor,args.historical,args.cargo,args.rustc,args.reference_receipt):
        cold.need(p.is_absolute() and p.resolve()==p,"FULL_INPUT_NOT_EXACT_PATH")
    rustup_root(args.rustc,args.cargo)
    cold.checked_source(args.source); cold.input_file(args.seed,lock['seed']['executable_sha256']);cold.input_file(args.seed_archive,lock['seed']['archive_sha256'])
    engine=json.loads(engine_build.ENGINE_LOCK.read_bytes())
    cold.input_file(args.reference_receipt,engine['artifact_report_sha256']);
    for n in ('rebuild.py','rebuild_engine.py','rebuild_matrix.py','rebuild_full.py'):
        f=cold.file_at(ROOT,'v30/contracts/tools/'+n); rows[f.relative_to(ROOT).as_posix()]=cold.sha(f)
    for n in ('test_contracts.py','test_vigoo_build.py','test_frames.py','test_engine_admission.py','test_pg_boot.py','test_native_boundary.py','frame_cases.py','engine_driver.rs','fixtures/engine-core.wat.in','fixtures/native_abi.blood','fixtures/native_abi.c'):
        f=cold.file_at(ROOT,'v30/tests/k0/'+n); rows[f.relative_to(ROOT).as_posix()]=cold.sha(f)
    for n in ('v30/contracts/tools/refcodec.py','v30/runner/lib.rs','v30/runner/frame.rs','v30/pg/bootstrap/bootstrap.c',
              'v30/pg/roles/k0_bootstrap.sql','docs/designs/v30/harness.wit'):
        f=cold.file_at(ROOT,n); rows[n]=cold.sha(f)
    return lock,rows


def one_round(d,args,lock,inputs):
    d.mkdir()
    for n in ('home','tmp','workspace'): (d/n).mkdir()
    bridge=cold.bridge_round(d,args.source,args.seed,lock)
    cold.need(bridge['bridge_pin_matches'],"COLD_BRIDGE_PIN_MISMATCH")
    profile=d/'offline.sb'; locations=(d/'unix-private-locations.txt').read_text().splitlines()
    cold.need(bool(locations),"UNIX_PROFILE_DRIFT")
    ipc=Path(locations[0])
    cold.need(ipc.parent==cold.UNIX_PARENT and profile.read_text()==cold.offline_profile(ipc),"UNIX_PROFILE_DRIFT")
    # One isolated parent profile for every child; exact executable paths for
    # Rust/Cargo and Blood; gate pins still verify clang/Wasm helper contents.
    run=[cold.SANDBOX,'-f',profile,Path(sys.executable).resolve(),'-B']
    stage=d/'inputs';stage.mkdir();kit=stage/'kit';kit.mkdir();
    env=cold.child_env(d/'home',d/'tmp') | {'PATH':'/opt/homebrew/opt/llvm/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin'}
    shutil.copyfile(d/'bridge-blood',kit/'bridge-blood');(kit/'bridge-blood').chmod(0o700)
    head=cold.unpack_git(args.source,lock['compiler']['commit'],['std'],kit,stage,env,profile,'GUEST_STD')
    cold.need(cold.tree_digest({n.removeprefix('std/'):v for n,v in head.items()})==lock['guest']['std_tree_sha256'],"GUEST_STD_DRIFT")
    rust=d/'rust-closure';rust.mkdir();rust_result=engine_build.build(rust,profile,vendor=args.vendor,historical=args.historical,
        rustc=args.rustc,cargo=args.cargo,strip=args.strip,strip_sha256=engine_build.STRIP_SHA)
    cold.need(rust_result['status']=='pass' and rust_result['count']==132 and rust_result['rebuilt_static']==123 and
              rust_result['rebuilt_proc_macros']==9,"COLD_ENGINE_NOT_CLOSED")
    def gate(label,script,args=(),timeout=450):
        p=d/label;p.mkdir();(p/'home').mkdir();(p/'tmp').mkdir()
        raw=cold.execute([*run,GATES/script,*args],p,env|{'HOME':str(p/'home'),'TMPDIR':str(p/'tmp')},label,timeout=timeout)
        with (p/'stdout').open('xb') as f:f.write(raw)
        return p,raw

    k01,plain=gate('k01','test_contracts.py')
    cold.need(sum(line.startswith(b'negative ') for line in plain.splitlines())==16,"K01_MATRIX")
    p=d/'k02-output';p.mkdir()
    k02,k02raw=gate('k02','test_vigoo_build.py',['--kit',kit,'--source',args.source,'--seed',args.seed,'--seed-archive',args.seed_archive,'--output-parent',p],timeout=560)
    guests=read_stage(k02raw,'K02','v30-k0-2-vigoo-build-report-v1')
    delivery=fresh_product(p)/'delivery'
    cold.need((delivery/'build.json').read_bytes()==k02raw and guests['manifest_sha256']==inputs['v30/contracts/manifest.toml'] and len(guests['rounds'])==4,"K02_CAUSAL_DELIVERY")
    p=d/'k03-output';p.mkdir(); _,k03raw=gate('k03','test_frames.py',['--kit',kit,'--source',args.source,'--output-parent',p]);
    frames=read_stage(k03raw,'K03','v30-k0-3-frame-gate-v1')
    cold.need(frames['independent_builds']==2 and frames['manifest_sha256']==inputs['v30/contracts/manifest.toml'] and len(frames['matrix']['rejections'])==38,"K03_COVERAGE")
    p=d/'k04-output';p.mkdir(); _,k04raw=gate('k04','test_engine_admission.py',['--deps',rust/'deps','--delivery',delivery,'--current-delivery-sha256',sha(k02raw),
        '--historical-receipt',args.reference_receipt,'--rustc',args.rustc,'--output-parent',p]); e=read_stage(k04raw,'K04','v30-k0-4-engine-gate-v1')
    cold.need(e['build_rounds']==2 and e['closure_sha256']==rust_result['closure_sha256'] and e['policy_case_count']==32 and
              e['delivery_admission']['current_report_sha256']==sha(k02raw),"K04_CAUSAL_RECEIPT")
    eout=fresh_product(p); a=(eout/'a/semantic.json').read_bytes();b=(eout/'b/semantic.json').read_bytes();
    cold.need(a==b and sha(a)==e['semantic_sha256'],"K04_SEMANTIC_DRIFT")
    common=['--pgembed-source',args.pgembed_source,'--scratch-parent',ipc]
    _,k05raw=gate('k05','test_pg_boot.py',[*common,'--distribution-root',args.pgembed_source/'src/pgembed/pginstall']); pg=read_stage(k05raw,'K05','v30-k0-5-pg-gate-v1')
    p=d/'k06-output';p.mkdir(); _,k06raw=gate('k06','test_native_boundary.py',[*common,'--kit',kit,'--source',args.source,'--output-parent',p]); native=read_stage(k06raw,'K06','v30-k0-6-native-gate-v1')
    refusal=matrix.reduce_matrix(engine=strict_report(a,'K04_SEMANTIC'),frames=frames,pg=pg,native=native)
    reports={f'k0{i}':sha(raw) for i,raw in enumerate((plain,k02raw,k03raw,k04raw,k05raw,k06raw),1)}
    result=dict(bridge_sha256=bridge['bridge_sha256'],guest_std_sha256=lock['guest']['std_tree_sha256'],engine_closure_sha256=rust_result['closure_sha256'],
                source_rebuilt_static=rust_result['rebuilt_static'],source_rebuilt_macros=rust_result['rebuilt_proc_macros'],
                wasm=e['artifact_sha256'],engine_binaries=e['runner_sha256'],native=native['artifacts']['modules'],gates=reports,refusal_matrix=refusal)
    # Preserve bridge_round's separate semantic.json, including network proof.
    result['bridge_receipt_sha256']=cold.sha(d/'semantic.json')
    result['engine_source_receipt_sha256']=cold.sha(rust/'report.json')
    with (d/'integrated-semantic.json').open('xb') as out:out.write(cold.encode(result))
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for field in ('source','seed','seed-archive','vendor','historical','rustc','cargo','strip','reference-receipt','pgembed-source','output-parent'):
        parser.add_argument('--'+field,type=Path,required=True)
    a=parser.parse_args()
    report={'schema':'v30-k0-7-integrated-rebuild-v1','full_k0_7_pass':False,'rounds':[],'not_run':NOT_RUN}
    try:
        os.umask(0o077)
        lock,inputs=all_inputs(a)
        root=cold.fresh_root(a.output_parent)
        print(f'Private integrated evidence: {root}',file=sys.stderr,flush=True)
        check_start_capacity(root,cold.UNIX_PARENT)
        for n in (1,2):
            # Preserve existing and first-round artifacts; enforce the reserve for
            # the new round, never recycle the first target as scratch space.
            check_round_capacity(root,cold.UNIX_PARENT)
            report['rounds'].append(one_round(root/f'round-{n}',a,lock,inputs))
            cold.need(all_inputs(a)[1]==inputs,'INTEGRATED_INPUT_DRIFT')
        cold.need(report['rounds'][0]==report['rounds'][1],'INTEGRATED_DRIFT')
        report.update(status='pass',full_k0_7_pass=True,inputs=inputs)
    except (ValueError, KeyError, OSError, cold.Refusal, subprocess.SubprocessError, struct.error) as exc:
        failure='MATRIX_REFUSED:'+str(exc) if isinstance(exc,matrix.MatrixError) else str(exc) if isinstance(exc,cold.Refusal) else type(exc).__name__
        report.update(status='incomplete',failure=failure)
    print(cold.encode(report).decode(),end=''); return 0 if report['full_k0_7_pass'] else 2


if __name__=='__main__':
    raise SystemExit(main())
