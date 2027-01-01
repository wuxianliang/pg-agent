#!/usr/bin/env python3
"""Exercise coordinator wiring without running the expensive cold-build gates.

Mocks model subprocess boundaries using retained report bytes. No mode on the
production coordinator accepts these mocks or prebuilt child-stage outputs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'v30/contracts/tools'))
import rebuild_full as job


def need(ok, label):
    if not ok:
        raise AssertionError(label)


def report(path):
    return path.read_bytes().splitlines(keepends=True)[0]


def exercise(where, data, *, corrupt=None):
    b=job.cold; rust=job.engine_build
    source=where/'source.git'; pg=where/'pgembed'; ref=where/'historical-receipt.json'; seed=where/'seed'; archive=where/'seed.tar.gz'
    rustc=where/'rustup/toolchains/isolated/bin/rustc'
    args=SimpleNamespace(source=source,pgembed_source=pg,reference_receipt=ref,seed=seed,seed_archive=archive,
                         vendor=where/'vendor',historical=where/'historical',rustc=rustc,cargo=rustc.with_name('cargo'),strip=where/'llvm-strip')
    expected_manifest=json.loads(data['k02'])['manifest_sha256']
    expected_bridge='a'*64
    std_body=b'file'
    std={'std/package.blood':hashlib.sha256(std_body).digest()}
    inputs={'v30/contracts/manifest.toml':expected_manifest}
    lock={'compiler':{'commit':'5'*40},'guest':{'std_tree_sha256':b.tree_digest({'package.blood':std['std/package.blood']})}}
    d=where/'round-1'; order=[]; policy_root=Path('/private/tmp/k07-synthetic-unused')

    def bridge(round,expected_source,expected_seed,expected_lock):
        need(round==d and expected_source==source and expected_seed==seed and expected_lock==lock,'bridge arguments')
        need(all(not any((d/n).iterdir()) for n in ('home','tmp','workspace')),'bridge did not start empty')
        (d/'bridge-blood').write_bytes(b'fixture'); (d/'offline.sb').write_text(b.offline_profile(policy_root));
        (d/'unix-private-locations.txt').write_text(str(policy_root)+'\n'); order.append('bridge')
        proof={'bridge_pin_matches':True,'bridge_sha256':expected_bridge,'fixture_only':True}
        (d/'semantic.json').write_bytes(b.encode(proof))
        return proof

    def explode(s,commit,members,kit,logs,env,profile,label):
        need((s,commit,members)==(source,'5'*40,['std']) and kit==d/'inputs/kit' and profile==d/'offline.sb' and label=='GUEST_STD','guest std handoff')
        need((kit/'bridge-blood').read_bytes()==b'fixture','fresh bridge copied')
        order.append('guest-std'); return std

    def cargo(where,profile,**kw):
        need(where==d/'rust-closure' and not any(where.iterdir()) and profile==d/'offline.sb','source closure not fresh')
        need(kw==dict(vendor=args.vendor,historical=args.historical,rustc=args.rustc,cargo=args.cargo,strip=args.strip,strip_sha256=rust.STRIP_SHA),'source closure args')
        (where/'deps').mkdir(); order.append('cargo');
        result=dict(status='pass',count=132,rebuilt_static=123,rebuilt_proc_macros=9,
                    closure_sha256='bad' if corrupt=='closure' else json.loads(data['k04'])['closure_sha256'])
        (where/'report.json').write_bytes(b.encode(result)); return result

    def execute(argv,cwd,env,label,timeout):
        need(argv[:3]==[b.SANDBOX,'-f',d/'offline.sb'] and argv[4]=='-B','child guard')
        need(cwd==d/label and env['HOME']==str(cwd/'home') and env['TMPDIR']==str(cwd/'tmp') and
             env['CARGO_NET_OFFLINE']=='true' and not any((cwd/'home').iterdir()),'child not isolated')
        need(argv[5]==job.GATES/('test_'+dict(k01='contracts',k02='vigoo_build',k03='frames',k04='engine_admission',k05='pg_boot',k06='native_boundary')[label]+'.py'),'wrong child gate')
        a=argv[6:]; order.append(label)
        def flag(name): return a[a.index(name)+1]
        if label in ('k02','k03','k06'):
            need(flag('--kit')==d/'inputs/kit' and flag('--source')==source,'gate did not use own round source/kit')
        if label in ('k05','k06'):
            need(flag('--pgembed-source')==pg and flag('--scratch-parent')==policy_root,'PG policy inherited')
        if label=='k05': need(flag('--distribution-root')==pg/'src/pgembed/pginstall','PG distribution')
        if label=='k02':
            need(flag('--seed')==seed and flag('--seed-archive')==archive,'seed handoff')
            delivery=flag('--output-parent')/'v30-k02-synthetic/delivery'; delivery.mkdir(parents=True)
            (delivery/'build.json').write_bytes(b'wrong' if corrupt=='receipt' else data[label])
            if corrupt=='extra-product':(flag('--output-parent')/'second').mkdir()
        if label=='k04':
            need(flag('--deps')==d/'rust-closure/deps' and flag('--delivery')==d/'k02-output/v30-k02-synthetic/delivery' and
                 flag('--current-delivery-sha256')==job.sha(data['k02']) and flag('--historical-receipt')==ref and
                 flag('--rustc')==args.rustc and 'RUSTUP_HOME' not in env,'engine did not consume its own round and explicit toolchain')
            dest=flag('--output-parent')/'k04-engine-synthetic'
            for n in ('a','b'):
                (dest/n).mkdir(parents=True); (dest/n/'semantic.json').write_bytes(b'bad' if corrupt=='semantic' and n=='b' else data['semantic'])
        if label=='k05' and corrupt=='not-pass':return b'{"schema":"v30-k0-5-pg-gate-v1","status":"blocked"}\n'
        if label=='k06' and corrupt=='dup':return b'{"status":"fail","status":"pass","schema":"v30-k0-6-native-gate-v1"}\n'
        return data[label]

    with patch.object(b,'bridge_round',bridge),patch.object(b,'unpack_git',explode),patch.object(rust,'build',cargo),patch.object(b,'execute',execute):
        observed=job.one_round(d,args,lock,inputs)
    need(order==['bridge','guest-std','cargo','k01','k02','k03','k04','k05','k06'],'stage order')
    need(observed['source_rebuilt_static']==123 and observed['source_rebuilt_macros']==9 and len(observed['refusal_matrix'])==19,'normalized result')
    need(observed['gates']=={f'k0{i}':job.sha(data[f'k0{i}']) for i in range(1,7)},'result not bound to child stdout')
    need(json.loads((d/'semantic.json').read_bytes())['fixture_only'] is True and
         observed['bridge_receipt_sha256']==b.sha(d/'semantic.json') and
         (d/'integrated-semantic.json').read_bytes()==b.encode(observed),'bridge evidence was overwritten')
    return observed


def capacity_controls():
    decisions={}
    for label,start,same,available,scratch_available,want in (
        ('same-volume-round-floor',False,True,18,0,None),('same-volume-round-below-floor',False,True,17,100,'INTEGRATED_CAPACITY'),
        ('split-volume-scratch-below-floor',False,False,30,13,'INTEGRATED_SCRATCH_CAPACITY'),
        ('split-volume-round-floors',False,False,18,14,None),('split-volume-evidence-below-floor',False,False,17,50,'INTEGRATED_CAPACITY'),
        ('same-volume-two-round-floor',True,True,26,0,None),('same-volume-start-below-floor',True,True,25,100,'INTEGRATED_CAPACITY'),
        ('split-volume-two-rounds-scratch-below-floor',True,False,26,17,'INTEGRATED_SCRATCH_CAPACITY'),
        ('split-volume-start-floors',True,False,26,18,None),
    ):
        evidence=SimpleNamespace(stat=lambda:SimpleNamespace(st_dev=1))
        scratch=SimpleNamespace(stat=lambda:SimpleNamespace(st_dev=1 if same else 2))
        checked=[]
        def disk(path):
            checked.append(path)
            return SimpleNamespace(free=(available if path is evidence else scratch_available)*job.GIB)
        with patch.object(job.shutil,'disk_usage',disk):
            check=job.check_start_capacity if start else job.check_round_capacity
            try:check(evidence,scratch)
            except job.cold.Refusal as e: observed=str(e)
            else:observed=None
        need(observed==want,(label,observed,want))
        need(checked==([evidence] if same or available<(26 if start else 18) else [evidence,scratch]),'wrong filesystem was checked')
        decisions[label]=observed or 'admitted'
    return decisions


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--output-parent',type=Path,required=True)
    for name in ('k01','k02','k03','k04','k05','k06','semantic'):
        cli.add_argument('--'+name,type=Path,required=True)
    a=cli.parse_args(); os.umask(0o077)
    data={name:report(getattr(a,name)) for name in ('k02','k03','k04','k05','k06','semantic')}; data['k01']=a.k01.read_bytes()
    parent=Path(tempfile.mkdtemp(prefix='k07-wiring-test-',dir=a.output_parent)).resolve()
    results=[]
    for i in (1,2):
        where=parent/f'wiring-{i}';where.mkdir();results.append(exercise(where,data))
    need(results[0]==results[1],'synthetic stage receipts differ by path')
    refusals={}
    for scenario,code in {'closure':'K04_CAUSAL_RECEIPT','receipt':'K02_CAUSAL_DELIVERY','extra-product':'STAGE_PRODUCT_SET',
                          'semantic':'K04_SEMANTIC_DRIFT','not-pass':'K05_REFUSED','dup':'K06_DUPLICATE_FIELD'}.items():
        where=parent/scenario;where.mkdir()
        try: exercise(where,data,corrupt=scenario)
        except job.cold.Refusal as e:
            need(str(e)==code,(scenario,code,str(e)));refusals[scenario]=code
        else:raise AssertionError('expected refusal: '+scenario)
    print(job.cold.encode(dict(schema='v30-k0-7-coordinator-wiring-test-v1',status='pass',synthetic_only=True,
          full_k0_7_pass=False,refusals=refusals,capacity_controls=capacity_controls(),ordered_gate_count=len(results[0]['gates']),report_sha256=job.sha(job.cold.encode(results[0])),
          coordinator_sha256=job.cold.sha(ROOT/'v30/contracts/tools/rebuild_full.py'))).decode(),end='')


if __name__=='__main__':
    main()
