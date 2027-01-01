#!/usr/bin/env python3
"""Rebuild the exact K0.4 Rust closure; never copy historical executable bytes.

The audited historical closure is read only for expected hashes and original
Mach-O link identity strings. Cold compilation and symbol packing must reproduce
all original bytes (including metadata and signatures) before admission.
"""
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
import tempfile
import tomllib

import rebuild as cold

ROOT=cold.ROOT
ENGINE_LOCK=ROOT/"v30/contracts/runner/engine.lock.json"
# Cranelift's historical build.rs discovered this project commit. This is NOT
# the Wasmtime source coordinate; it is an input only to version.rs generation.
LEGACY_CONTEXT="2b9d8a9b8a0e915556e0cd9d5adebc21a7adcd0c"
CARGO_SHA="6d576d8058f8ca643e8fce55b64ee3c614ba64c9da2e536bae843e6a2e1f3951"
STRIP_SHA="e3d7523b80a734baaa2d7d852484b83e26a804906e26f67ea44d9dcc7fa40256"
VENDOR_AUDIT_SHA="d39352659455d01cb6caeb487dfd47ad5d0edf1cc889db0fb9ac1e77c6065604"
PACKAGE='''[workspace]
[package]
name="g9-engine-host"
version="0.1.0"
edition="2024"
[dependencies]
wasmtime={version="=52.0.1",default-features=false,features=["runtime","cranelift","component-model","component-model-async"]}
sha2="=0.10.9"
serde_json="=1.0.157"
futures="=0.3.34"
'''
DRIVER='''from pathlib import Path
import json, os, sys
args=sys.argv[1:]
if "-dynamiclib" in args:
    ids=json.loads(Path(os.environ["K07_MACRO_IDS"]).read_bytes())
    target=Path(args[args.index("-o")+1]).resolve()
    if target.parent!=Path(os.environ["K07_MACRO_DIR"]) or target.name not in ids or any("install_name" in a for a in args):
        raise SystemExit("unexpected macro link invocation")
    args.append("-Wl,-install_name,"+ids[target.name])
    with open(os.environ["K07_MACRO_LOG"],"a") as f:
        f.write(target.name+"\\n")
os.execv("/usr/bin/cc",["/usr/bin/cc",*args])
'''


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def index(deps):
    cold.need(all(p.is_file() and not p.is_symlink() and p.suffix in (".rlib",".dylib") for p in deps.iterdir()),"CLOSURE_LAYOUT")
    return {p.name:cold.sha(p) for p in deps.iterdir()}


def index_digest(rows):
    return sha_bytes(b"".join(n.encode()+b"\0"+bytes.fromhex(v) for n,v in sorted(rows.items())))


def vendor_audit(vendor, origin_lock):
    rows={}; count=0
    for rec in tomllib.loads(origin_lock.read_text())["package"]:
        if "checksum" not in rec:
            continue
        n=f"{rec['name']}-{rec['version']}"
        d=vendor/cold.relpath(n)
        checksum=json.loads(cold.file_at(d,".cargo-checksum.json").read_bytes())
        cold.need(d.resolve()==d and checksum["package"]==rec["checksum"],"VENDOR_PACKAGE_DRIFT")
        files={p.relative_to(d).as_posix():p for p in d.rglob('*') if p.is_file() and p.name not in ('.cargo-checksum.json','.cargo-ok')}
        cold.need(files.keys()==checksum["files"].keys(),"VENDOR_MEMBER_SET")
        for rel,digest in checksum["files"].items():
            p=cold.file_at(d,rel)
            cold.need(cold.sha(p)==digest,"VENDOR_FILE_DRIFT")
        rows[n]=dict(package_checksum=checksum["package"],files=len(files),source_index_sha256=sha_bytes(cold.encode(checksum["files"]).rstrip(b"\n")))
        count+=len(files)
    proof=dict(schema="v30-k0-7-cargo-source-audit-v1",packages=len(rows),files=count,origin_lock_sha256=cold.sha(origin_lock),package_index=rows,source_build="not_run",archive_attestation="local_vendor_checksums_only")
    digest=sha_bytes(cold.encode(proof))
    cold.need(digest==VENDOR_AUDIT_SHA,"VENDOR_AUDIT_PIN")
    return digest


def install_id(f):
    raw=f.read_bytes(); cold.need(raw[:4]==b"\xcf\xfa\xed\xfe","MACRO_NOT_MACHO64")
    commands=struct.unpack_from('<I',raw,16)[0]; pos=32; ids=[]
    for _ in range(commands):
        kind,size=struct.unpack_from('<II',raw,pos)
        cold.need(8<=size<=len(raw)-pos,"MACRO_LOAD_COMMAND")
        cmd=raw[pos:pos+size]; pos+=size
        if kind==13:
            offset=struct.unpack_from('<I',cmd,8)[0]
            cold.need(24<=offset<size and b"\0" in cmd[offset:],"MACRO_LOAD_COMMAND")
            ids.append(cmd[offset:].split(b"\0",1)[0].decode())
    cold.need(len(ids)==1 and ids[0].startswith('/') and ids[0].endswith('/'+f.name) and
              not any(ch in ids[0] for ch in ',\n\r'),"MACRO_LINK_ID_INVALID")
    return ids[0]


def build(stage, profile, *, vendor, historical, rustc, cargo, strip, strip_sha256):
    engine=json.loads(ENGINE_LOCK.read_bytes())
    cold.need(stage.is_dir() and not any(stage.iterdir()),"COLD_ENGINE_OUTPUT_NOT_EMPTY")
    cold.need(shutil.disk_usage(stage).free>=14*1024**3,"COLD_ENGINE_CAPACITY")
    for path in (vendor,historical,rustc,cargo):
        cold.need(path.is_absolute() and path.resolve()==path,"ENGINE_INPUT_NOT_EXACT_PATH")
    cold.need(strip.is_absolute() and strip.name=="llvm-strip" and strip.is_file() and
              cold.sha(strip)==strip_sha256==STRIP_SHA,"LLVM_STRIP_DRIFT")
    cold.input_file(rustc,engine['rustc_sha256']);cold.input_file(cargo,CARGO_SHA)
    origin_lock=historical/'origin-Cargo.lock';cold.input_file(origin_lock,engine['origin_cargo_lock_sha256'])
    prior=index(historical/'deps');cold.need(len(prior)==engine['closure_count'] and index_digest(prior)==engine['closure_sha256'],"HISTORICAL_CLOSURE_DRIFT")
    verified_vendor=vendor_audit(vendor,origin_lock)
    ids={n:install_id(historical/'deps'/n) for n in prior if n.endswith('.dylib')}
    cold.need(len(ids)==9,"MACRO_LINK_ID_SET")
    # Cargo loads ancestor config before its own profile. This workspace must be
    # outside the repo; only the final closure and diagnostics live at stage.
    work=Path(tempfile.mkdtemp(prefix='pg30-k07-rust-',dir=cold.UNIX_PARENT)).resolve()
    (stage/'private-workspace.txt').write_text(str(work)+'\n')
    for n in ('home','cargo-home','tmp','candidate','driver'): (work/n).mkdir()
    source=work/'candidate'; (source/'.cargo').mkdir(); (source/'src').mkdir()
    (source/'Cargo.toml').write_text(PACKAGE)
    (source/'src/main.rs').write_text('fn main() {}\n')  # only dependency producer, not the runner
    (source/'.cargo/config.toml').write_text('[source.crates-io]\nreplace-with="local-verified"\n[source.local-verified]\ndirectory='+json.dumps(str(vendor))+'\n')
    shutil.copyfile(origin_lock,source/'Cargo.lock')
    (stage/'private-link-identities.json').write_bytes(cold.encode(ids))
    cc=work/'driver/cc'; cc.write_text('#!'+str(Path(sys.executable).resolve())+'\n'+DRIVER); cc.chmod(0o700)
    env=cold.child_env(work/'home',work/'tmp') | {'CARGO_HOME':str(work/'cargo-home'),'CARGO_TARGET_DIR':str(source/'target'),
        'CARGO_BUILD_JOBS':'4','CARGO_INCREMENTAL':'0','PATH':f'{work}/driver:/opt/homebrew/opt/llvm/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin',
        'RUSTC':str(rustc),'RUSTFLAGS':f'--remap-path-prefix={vendor}=vendor --remap-path-prefix={source}=g9-host',
        'CLANG_NO_DEFAULT_CONFIG':'1','K07_MACRO_IDS':str(stage/'private-link-identities.json'),
        'K07_MACRO_DIR':str(source/'target/release/deps'),'K07_MACRO_LOG':str(stage/'driver.log')}
    outer=[cold.SANDBOX,'-f',profile]; git=[*outer,'/usr/bin/git']; bare=work/'legacy-context.git'
    obj=cold.execute([*git,'-C',ROOT,'cat-file','commit',LEGACY_CONTEXT],stage,env,'HISTORICAL_CONTEXT_READ')
    cold.execute([*git,'init','--bare',bare],stage,env,'HISTORICAL_CONTEXT_INIT')
    got=cold.execute([*git,'--git-dir='+str(bare),'hash-object','-w','-t','commit','--stdin'],stage,env,'HISTORICAL_CONTEXT_STORED',data=obj)
    cold.need(got.decode().strip()==LEGACY_CONTEXT,"HISTORICAL_CONTEXT_MISMATCH")
    (bare/'HEAD').write_text(LEGACY_CONTEXT+'\n');env['GIT_DIR']=str(bare)
    cold.execute([*outer,cargo,'build','--release','--offline','--locked'],source,env,'COLD_CARGO_RELEASE',timeout=900)
    cold.need(sorted((stage/'driver.log').read_text().splitlines())==sorted(ids),"MACRO_LINK_CALLS")
    produced=source/'target/release/deps'; names={p.name for p in produced.iterdir() if p.suffix in ('.rlib','.dylib')}
    cold.need(names==prior.keys() and cold.sha(source/'Cargo.lock')==engine['origin_cargo_lock_sha256'],"COLD_ENGINE_ARTIFACT_SET")
    result=stage/'deps';result.mkdir()
    for n,expected in prior.items():
        candidate=cold.file_at(produced,n); out=result/n
        if n in ids:
            cold.need(install_id(candidate)==ids[n],"COLD_MACRO_LINK_ID")
            # Keep the literal invoker name llvm-strip; the underlying multicall
            # binary behaves differently when invoked as llvm-objcopy.
            cold.execute([*outer,strip,'--strip-debug','-o',out,candidate],stage,env,n+'-STRIP',timeout=45)
        else:
            with out.open('xb') as f, candidate.open('rb') as src:shutil.copyfileobj(src,f)
        cold.need(cold.sha(out)==expected,"COLD_ENGINE_MEMBER_DRIFT")
    digest=index_digest(index(result));cold.need(digest==engine['closure_sha256'],"COLD_ENGINE_CLOSURE_DRIFT")
    shutil.copyfile(source/'Cargo.lock',stage/'origin-Cargo.lock')
    report=dict(schema="v30-k0-7-engine-closure-v1",status="pass",historical_closure_used_for="hashes_and_link_identity_only",
                count=len(prior),rebuilt_static=len(prior)-len(ids),rebuilt_proc_macros=len(ids),vendor_audit_sha256=verified_vendor,
                origin_lock_sha256=engine['origin_cargo_lock_sha256'],llvm_strip_sha256=strip_sha256,cargo_sha256=CARGO_SHA,
                rustc_sha256=engine['rustc_sha256'],legacy_build_context=LEGACY_CONTEXT,closure_sha256=digest,
                full_k0_7_pass=False)
    (stage/'report.json').write_bytes(cold.encode(report))
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for field in ('vendor','historical','rustc','cargo','strip','output-parent'):
        parser.add_argument('--'+field,type=Path,required=True)
    parser.add_argument('--strip-sha256',required=True)
    a=parser.parse_args()
    try:
        os.umask(0o077); stage=cold.fresh_root(a.output_parent); profile,proof=cold.attest(stage)
        where=stage/'closure';where.mkdir(); print(f'Private engine rebuild: {stage}',file=sys.stderr,flush=True)
        report=build(where,profile,vendor=a.vendor,historical=a.historical,rustc=a.rustc,cargo=a.cargo,
                     strip=a.strip,strip_sha256=a.strip_sha256); report['network']=proof
    except (ValueError,KeyError,OSError,cold.Refusal,struct.error,subprocess.SubprocessError) as exc:
        report={'schema':'v30-k0-7-engine-closure-v1','status':'incomplete','failure':str(exc) if isinstance(exc,cold.Refusal) else type(exc).__name__,'full_k0_7_pass':False}
    print(cold.encode(report).decode(),end=''); return 0 if report['status']=='pass' else 2


if __name__=='__main__':
    raise SystemExit(main())
