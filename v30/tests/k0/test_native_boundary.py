#!/usr/bin/env python3
"""K0.6: offline build and live qualification on owned PostgreSQL 18.4 clusters."""
from __future__ import annotations

import argparse
from collections import Counter
import ctypes as C
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time
import tomllib

import frame_cases as cases
import test_pg_boot as k05
import test_vigoo_build as k02

ROOT = k05.ROOT
EXT = ROOT / "v30/pg/extension"
CODEC = ROOT / "v30/kernel/codec"
FIXTURE = Path(__file__).with_name("fixtures")
INSTALL = ROOT / "v30/contracts/pg/native-install.json"
VERSION = "0.1.0"
PORT = "55486"
NOT_RUN = ["aorta", "reverse_spi", "pg_async", "fatal_or_nested_trap", "native_oom",
           "production_admission", "relocation", "full_offline_rebuild"]


def need(ok, code):
    if not ok:
        raise ValueError(code)


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode() + b"\n"


def run(argv, env, cwd, *, log=None, data=None, timeout=120):
    p = subprocess.run(argv, cwd=cwd, env=env, input=data, capture_output=True, timeout=timeout)
    if log is not None:
        with log.open("xb") as f:
            f.write(p.stdout + p.stderr)
    need(p.returncode == 0, "COMMAND_FAILED:" + (log.stem if log else Path(argv[0]).name))
    return p.stdout


def dev_env(home, tmp):
    return {"HOME":str(home), "TMPDIR":str(tmp), "PATH":"/usr/bin:/bin:/usr/sbin:/sbin", "LC_ALL":"C",
            "TZ":"UTC", "BLOOD_TOOLCHAIN":"local", "BLOOD_OFFLINE":"1", "BLOOD_JOBS":"2", "BLOOD_THREADS":"2",
            "BLOOD_CC":"/usr/bin/clang"}


def inputs(args):
    source = args.pgembed_source.resolve(strict=True)
    bundle = (source / "src/pgembed/pginstall").resolve(strict=True)
    _, pg_digest, pg = k05.inputs(source, bundle)
    manifest = tomllib.loads(k05.MANIFEST.read_text())
    lock = k02.read_toml(k02.repo_file(manifest["build"]["lock_path"], "LOCK_PATH"), "LOCK_INVALID")
    k02.validate_lock(lock)
    commit = lock["compiler"]["commit"]
    cache = Path.home() / "Library/Caches/pg-agent/v30"
    kit = (args.kit or cache / commit).resolve(strict=True)
    src = (args.source or cache / "vigoo-inputs" / f"source-{commit[:8]}-{lock['compiler']['std_commit'][:8]}" / "blood.git").resolve(strict=True)
    bridge, std = kit / "bridge-blood", kit / "std"
    k02.check_fingerprint(bridge,lock["compiler"]["bridge_sha256"],"BRIDGE_DRIFT")
    k02.std_matches(std,lock["guest"]["std_tree_sha256"])
    index = k02.git_object_index(src,commit,["pkg/cbor"])
    cbor = {p:k02.source_git(src,"show",f"{commit}:{p}") for p in index}
    need(all(k02.digest(raw)==index[p] for p,raw in cbor.items()), "CBOR_DRIFT")
    clang_path = Path(shutil.which("clang") or "/usr/bin/clang").resolve()
    clang = k02.sha(clang_path)
    need(clang == lock["tools"]["clang_sha256"], "CLANG_DRIFT")
    hdr = k02.tree_digest(k02.tree_index(bundle/"include/postgresql/server"))
    frame_profile = manifest["extensions"]["k0_3_frames"]
    k02.check_fingerprint(k02.repo_file(frame_profile["profile"],"FRAME_PATH"),frame_profile["profile_sha256"],"FRAME_DRIFT")
    names = ("pgagent_blood.control",f"pgagent_blood--{VERSION}.sql")
    source_files = (EXT/"check.blood",EXT/"package.blood",EXT/"shim.c",*[EXT/n for n in names],
                    CODEC/"frame.blood",CODEC/"package.blood")
    pins = dict(pg_distribution_sha256=pg_digest, server_headers_sha256=hdr, compiler_commit=commit,
                bridge_sha256=lock["compiler"]["bridge_sha256"], std_tree_sha256=lock["guest"]["std_tree_sha256"],
                cbor_tree_sha256=k02.tree_digest(index), clang_sha256=clang,
                frame_profile_sha256=frame_profile["profile_sha256"],
                sources={p.relative_to(ROOT).as_posix():k02.sha(p) for p in source_files})
    return manifest, bundle, pg, bridge, std, cbor, pins, names, clang_path


def build(root, bundle, bridge, std, cbor, pins, names, clang):
    root.mkdir()
    home,tmp,ws,overlay=(root/n for n in ("home","tmp","workspace","overlay"))
    for p in (home,tmp,ws,overlay): p.mkdir()
    env={**dev_env(home,tmp), "BLOOD_CC":str(clang)}
    shutil.copytree(std,ws/"std")
    k02.std_matches(ws/"std",pins["std_tree_sha256"])
    for rel,data in cbor.items():
        p=ws/rel; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(data)
    for name in ("nativecheck","kernel","abifixture"):
        (ws/name).mkdir()
    for name in ("package.blood","frame.blood"): shutil.copyfile(CODEC/name,ws/"kernel"/name)
    for name in ("package.blood","check.blood"): shutil.copyfile(EXT/name,ws/"nativecheck"/name)
    shutil.copyfile(FIXTURE/"native_abi.blood",ws/"abifixture/main.blood")
    (ws/"abifixture/package.blood").write_text('Package { name: "abifixture", src: ".", caps: [], ffi: Ffi { symbols: ["k06_fixture"] } }\n')
    (ws/"workspace.blood").write_text('Workspace { members: ["std", "pkg/cbor", "kernel", "nativecheck", "abifixture"] }\n')
    control,library,fixture_lib = overlay/"extension",overlay/"lib",root/"fixture-lib"
    control.mkdir(); library.mkdir(); fixture_lib.mkdir()
    for name in names: shutil.copyfile(EXT/name,control/name)
    pkg_specs = (("nativecheck","pgagent_blood","native",EXT/"shim.c","pgagent_check_offer"),
                 ("abifixture","k06_abi","fixture",FIXTURE/"native_abi.c","k06_abi_sql"))
    names_by_lib = {}
    for pkg,mod,base,shim,symbol in pkg_specs:
        for action in ("check","lint"):
            cmd=[bridge,action,pkg]+(["--offline"] if action=="check" else [])
            run(cmd,env,ws,log=root/f"{pkg}-{action}.log")
        header,archive=ws/f"{base}.h",ws/f"lib{base}.a"
        prefix=["--rt-prefix","fixture"] if base=="fixture" else []
        run([bridge,"build",pkg,"--dev","--offline","--emit","staticlib",*prefix,
             "--emit-header",header,"-o",archive],env,ws,log=root/f"{pkg}-build.log",timeout=300)
        modfile=(library if base=="native" else fixture_lib)/(mod+".dylib")
        exports=["_Pg_magic_func",f"_pg_finfo_{symbol}",f"_{symbol}"]
        exp=ws/f"{base}.exports"; exp.write_text("\n".join(exports)+"\n")
        run([clang,"-std=gnu17","-Wall","-Wextra","-Werror","-Wno-unused-parameter",
             "-Wno-ignored-attributes","-mmacosx-version-min=26.0","-bundle","-undefined","dynamic_lookup",
             "-Wl,-exported_symbols_list,"+str(exp),"-I",ws,"-I",bundle/"include/postgresql/server",
             shim,archive,"-o",modfile],env,ws,log=root/f"{pkg}-clang.log")
        actual=run(["/usr/bin/nm","-gUj",modfile],env,ws).decode().splitlines()
        need(sorted(actual)==sorted(exports),"EXPORT_SET:"+mod)
        names_by_lib[mod]=sorted(actual)
    return overlay, dict(control={n:k02.sha(control/n) for n in names},
        modules={p.name:k02.sha(p) for p in sorted(library.iterdir())}, headers={"native.h":k02.sha(ws/"native.h")},
        exports={"pgagent_blood":names_by_lib["pgagent_blood"]},
        test_fixture={"module_sha256":k02.sha(fixture_lib/"k06_abi.dylib"),"header_sha256":k02.sha(ws/"fixture.h"),
                      "exports":names_by_lib["k06_abi"]})


class Libpq:
    def __init__(self, lib):
        self.lib=C.CDLL(str(lib), mode=C.RTLD_LOCAL)
        p, s, i = C.c_void_p,C.c_char_p,C.c_int
        def api(name,res,*arg):
            f=getattr(self.lib,"PQ"+name); f.restype=res; f.argtypes=arg; setattr(self,name,f)
        api("libVersion",i); api("connectdbParams",p,C.POINTER(s),C.POINTER(s),i)
        for name in ("status","serverVersion","backendPID","socket","transactionStatus"):
            api(name,i,p)
        api("finish",None,p); api("execParams",p,p,s,i,p,C.POINTER(s),C.POINTER(i),C.POINTER(i),i)
        api("resultStatus",i,p); api("resultErrorField",s,p,i); api("clear",None,p)
        api("ntuples",i,p); api("nfields",i,p); api("getvalue",s,p,i,i); api("getisnull",i,p,i,i)
        api("encryptPasswordConn",p,p,s,s,s); api("freemem",None,p)
        need(self.libVersion()==180004,"LIBPQ_VERSION")

    def connect(self, sock, user, password):
        items={"host":str(sock),"port":PORT,"user":user,"dbname":"postgres","password":password,
               "passfile":"/dev/null","connect_timeout":"2","require_auth":"scram-sha-256","sslmode":"disable",
               "gssencmode":"disable","options":"-c statement_timeout=10000 -c lock_timeout=10000"}
        arr=C.c_char_p*(len(items)+1)
        return self.connectdbParams(arr(*(k.encode() for k in items)),arr(*(v.encode() for v in items.values())),0)

    def exec(self, conn, sql, values=(), *, binary=(), expected=None):
        n=len(values)
        strings=tuple(v if v is None or type(v) is bytes else str(v).encode() for v in values)
        pv=(C.c_char_p*n)(*strings); lengths=(C.c_int*n)(*(len(v) if v is not None else 0 for v in strings))
        modes=(C.c_int*n)(*(int(j in binary) for j in range(n)))
        res=self.execParams(conn,sql.encode(),n,None,pv,lengths,modes,0)
        need(res,"LIBPQ_REQUEST_FAILED")
        try:
            status=self.resultStatus(res)
            if expected:
                err=self.resultErrorField(res,ord("C"))
                need(status==7 and err==expected.encode(),"SQLSTATE_MISMATCH:"+expected+":"+str(err))
                return self.resultErrorField(res,ord("M")).decode()
            if status not in (1,2):
                err=self.resultErrorField(res,ord("C"))
                # Query text and database diagnostics never enter public reports.
                raise ValueError("PG_COMMAND_FAILED:"+(err.decode() if err else "unknown"))
            return [[None if self.getisnull(res,r,c) else self.getvalue(res,r,c).decode()
                     for c in range(self.nfields(res))] for r in range(self.ntuples(res))]
        finally:
            self.clear(res)

    def scalar(self,conn,sql):
        rows=self.exec(conn,sql)
        need(len(rows)==1 and len(rows[0])==1,"SCALAR_SHAPE")
        return rows[0][0]

    def verifier(self,conn,secret,user):
        ptr=self.encryptPasswordConn(conn,secret.encode(),user.encode(),b"scram-sha-256")
        need(ptr,"SCRAM_VERIFIER")
        try:
            value=C.string_at(ptr).decode("ascii")
            need(value.startswith("SCRAM-SHA-256$") and "'" not in value,"SCRAM_VERIFIER")
            return value
        finally:
            self.freemem(ptr)


def pg_round(root,bundle,overlay,*,fixture,scratch_parent):
    scratch=Path(tempfile.mkdtemp(prefix="pg30-k06-",dir=scratch_parent)).resolve()
    data,sock=scratch/"data",scratch/"sock"
    sock.mkdir(mode=0o700)
    label="fixture" if fixture else "product"
    (root/f"{label}-pg-private-location.txt").write_text(str(scratch)+"\n")
    pg_env=dev_env(root/"home",root/"tmp")
    installer, caller=secrets.token_hex(32),secrets.token_hex(32)
    run([bundle/"bin/initdb","-D",data,"--auth-local=scram-sha-256","--auth-host=reject","--locale=C","--encoding=UTF8",
         "--username=k06_install","--pwfile=/dev/fd/0"],pg_env,scratch,log=root/f"{label}-initdb.log",data=(installer+"\n").encode())
    libpath=str(overlay/"lib") + (":"+str(root/"fixture-lib") if fixture else "")
    settings={"listen_addresses":"","unix_socket_permissions":"0700","shared_preload_libraries":"",
              "local_preload_libraries":"","session_preload_libraries":"","extension_control_path":str(overlay),
              "dynamic_library_path":libpath,"password_encryption":"scram-sha-256",
              "log_statement":"none","log_min_error_statement":"panic","log_min_duration_statement":"-1","log_line_prefix":"%e "}
    pq=Libpq(bundle/"lib/libpq.5.dylib")
    pipes=[]; server=None; socket_file=sock/f".s.PGSQL.{PORT}"
    def connect(role, secret):
        c=pq.connect(sock,role,secret)
        if c: pipes.append(c)
        return c
    def close(conn):
        pipes.remove(conn); pq.finish(conn)
    try:
        argv=[bundle/"bin/postgres","-D",data,"-k",sock,"-p",PORT]
        for name,value in settings.items(): argv.extend(("-c",f"{name}={value}"))
        with (root/f"{label}-postgres.log").open("xb") as out:
            server=subprocess.Popen(argv,cwd=scratch,env=pg_env,stdin=subprocess.DEVNULL,stdout=out,stderr=out)
        expiry=time.monotonic()+25
        while time.monotonic()<expiry and server.poll() is None:
            if socket_file.exists():
                s=socket_file.lstat()
                need(stat.S_ISSOCK(s.st_mode) and s.st_uid==os.geteuid() and stat.S_IMODE(s.st_mode)==0o700,"SOCKET_IDENTITY")
                a=connect("k06_install",installer)
                if a and pq.status(a)==0: break
                if a: close(a)
            time.sleep(0.05)
        else:
            raise ValueError("OWNED_POSTMASTER_NOT_READY")
        need(pq.serverVersion(a)==180004 and pq.scalar(a,"SHOW data_directory")==str(data),"INSTANCE_IDENTITY")
        need(pq.scalar(a,"SHOW listen_addresses")=="" and pq.scalar(a,"SHOW extension_control_path")==str(overlay)
             and pq.scalar(a,"SHOW dynamic_library_path")==libpath,"OVERLAY_IDENTITY")
        with socket.fromfd(pq.socket(a),socket.AF_UNIX,socket.SOCK_STREAM) as s:
            need(s.getpeername()==str(socket_file),"UNIX_PEER")
        need(pq.scalar(a,"SELECT inet_server_addr() IS NULL AND inet_client_addr() IS NULL")=="t","UNIX_TRANSPORT")
        need(pq.scalar(a,"SELECT default_version FROM pg_available_extensions WHERE name='pgagent_blood'")==VERSION,"AVAILABLE_VERSION")
        no_library=scratch/"no-library"; no_library.mkdir()
        pq.exec(a,"BEGIN")
        pq.exec(a,"SELECT set_config('dynamic_library_path',$1,true)",[str(no_library)])
        pq.exec(a,"CREATE EXTENSION pgagent_blood",expected="58P01")
        need(pq.transactionStatus(a)==3,"FAILED_INSTALL_NOT_ABORTED")
        pq.exec(a,"ROLLBACK")
        need(pq.scalar(a,"SELECT count(*) FROM pg_extension WHERE extname='pgagent_blood'")=="0","FAILED_INSTALL_VISIBLE")
        pq.exec(a,"BEGIN")
        pq.exec(a,"CREATE EXTENSION pgagent_blood")
        need(pq.scalar(a,"SELECT extversion FROM pg_extension WHERE extname='pgagent_blood'")==VERSION,"INSTALLED_VERSION")
        for statement in (
            "CREATE ROLE k06_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS",
            "REVOKE ALL ON DATABASE postgres FROM PUBLIC", "REVOKE CREATE ON SCHEMA public FROM PUBLIC",
            "GRANT CONNECT ON DATABASE postgres TO k06_runtime", "GRANT USAGE ON SCHEMA pgagent_native TO k06_runtime",
            "GRANT EXECUTE ON FUNCTION pgagent_native.check_offer(bytea,bytea,bigint,integer) TO k06_runtime",
            "ALTER ROLE k06_runtime SET search_path TO pg_catalog", "CREATE TABLE pgagent_native.k06_guard (n int NOT NULL)",
            "INSERT INTO pgagent_native.k06_guard VALUES(17)",
            "CREATE TABLE pgagent_native.k06_input (payload bytea)",
            "ALTER TABLE pgagent_native.k06_input ALTER COLUMN payload SET STORAGE EXTERNAL",
        ): pq.exec(a,statement)
        # Installation role creates purpose-built TOAST controls; runtime cannot write tables.
        large=cases.ref.seal(cases.fixture(4))
        for payload in (large.canonical,b"x"*(cases.ref.FRAME_MAX+1)):
            pq.exec(a,"INSERT INTO pgagent_native.k06_input VALUES ($1::bytea)",[payload],binary=(0,))
        toast_rel=pq.scalar(a,"SELECT reltoastrelid::regclass::text FROM pg_class WHERE oid='pgagent_native.k06_input'::regclass")
        need(re.fullmatch(r"pg_toast\.pg_toast_[0-9]+",toast_rel or "") and
             pq.scalar(a,f"SELECT count(DISTINCT chunk_id) FROM {toast_rel}")=="2","TOAST_EXTERNAL_NOT_OBSERVED")
        verifier=pq.verifier(a,caller,"k06_runtime")
        pq.exec(a,f"ALTER ROLE k06_runtime PASSWORD '{verifier}'")
        if fixture:
            pq.exec(a,"CREATE SCHEMA k06_test")
            pq.exec(a,"CREATE FUNCTION k06_test.abi(bytea,integer) RETURNS integer AS '$libdir/k06_abi','k06_abi_sql' LANGUAGE C STRICT")
            pq.exec(a,"REVOKE ALL ON SCHEMA k06_test FROM PUBLIC")
            pq.exec(a,"REVOKE ALL ON FUNCTION k06_test.abi(bytea,integer) FROM PUBLIC")
            pq.exec(a,"GRANT USAGE ON SCHEMA k06_test TO k06_runtime")
            pq.exec(a,"GRANT EXECUTE ON FUNCTION k06_test.abi(bytea,integer) TO k06_runtime")
        pq.exec(a,"COMMIT")
        b=connect("k06_runtime",caller)
        need(b and pq.status(b)==0 and pq.serverVersion(b)==180004,"RESTRICTED_SCRAM")
        pid=pq.backendPID(b)
        need(pid>0 and pq.scalar(b,"SELECT current_user") == "k06_runtime", "RESTRICTED_IDENTITY")
        def loaded(conn, name, path):
            need(pq.scalar(conn,"SELECT count(*) FROM pg_get_loaded_modules() WHERE file_name='"+name+"'")=="1","MODULE_CATALOG")
            # PG 18 deliberately reports only basenames. Use the owned live PID for the image path.
            listing=run(["/usr/sbin/lsof","-nP","-a","-p",str(pq.backendPID(conn)),"-d","txt","-Fn"],pg_env,scratch)
            images=[line[1:].decode() for line in listing.splitlines() if line.startswith(b"n")]
            need([x for x in images if Path(x).name==name]==[str(path)],"MODULE_IMAGE_IDENTITY")
        loaded(a,"pgagent_blood.dylib",overlay/"lib/pgagent_blood.dylib")
        if not fixture:
            need(pq.scalar(a,"SELECT to_regnamespace('k06_test') IS NULL")=="t","FIXTURE_SCHEMA_PRESENT")
        need(pq.scalar(a,"SELECT rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls FROM pg_roles WHERE rolname='k06_runtime'")=="f","ROLE_FLAGS")
        need(pq.scalar(a,"SELECT count(*) FROM pg_auth_members WHERE member='k06_runtime'::regrole")=="0","ROLE_MEMBERSHIPS")
        need(pq.scalar(a,"SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace CROSS JOIN LATERAL aclexplode(p.proacl) x WHERE n.nspname='pgagent_native' AND x.grantee=0")=="0","PUBLIC_EXECUTE")
        pq.exec(a,"ALTER ROLE k06_install NOLOGIN PASSWORD NULL")
        refused=connect("k06_install",installer)
        need(refused and pq.status(refused)!=0,"INSTALL_LOGIN_STILL_OPEN"); close(refused)

        checks=Counter()
        check_sql="SELECT pgagent_native.check_offer($1::bytea,$2::bytea,$3::bigint,$4::integer)"
        def verify(case, raw, expected_binding, ident, tag, *, expected=None, value=None):
            out=pq.exec(b,check_sql,[raw,expected_binding,ident,tag],binary=(0,1),expected=expected)
            if not expected: need(out==[[str(value)]],case+"_VALUE")
            checks[expected or str(value)]+=1
            return out
        def check(case, sealed, ident, tag, **kw):
            return verify(case,sealed.canonical,sealed.binding,ident,tag,**kw)
        def same(state):
            need(pq.backendPID(b)==pid and pq.transactionStatus(b)==state,"BACKEND_STATE")
        empty=cases.ref.seal(cases.fixture(0)); full=cases.ref.seal(cases.fixture(1))
        check("empty",empty,-1,-1,value=0)
        loaded(b,"pgagent_blood.dylib",overlay/"lib/pgagent_blood.dylib")
        for ident, action, _ in cases.fixture(1)[20]: check("family",full,ident,action[0],value=1)
        for ident,tag in ((0,5),(-1,0),(0,-1),(-2,-1),(1<<32,0),(0,6),(77,0)):
            check("scalar",full,ident,tag,expected="22023")
        check("nonempty-abstain",full,-1,-1,expected="22023")
        check("empty-id-zero",empty,0,0,expected="22023")
        for i in range(4):
            values=[empty.canonical,empty.binding,-1,-1]; values[i]=None
            verify("null",*values,expected="22023")
        verify("stale",empty.canonical,bytes(32),-1,-1,expected="22023")
        verify("bad-binding-width",empty.canonical,b"x",-1,-1,expected="22023")
        for case,(raw,_) in cases.raw_cases().items():
            # A valid commitment to malformed bytes must not mask a permissive parser.
            verify(case,raw,cases.ref.sha256(cases.ref.DOMAIN+raw).digest(),-1,-1,expected="22023")
        for i in (2,3,4):
            sealed=cases.ref.seal(cases.fixture(i))
            check("boundary",sealed,0 if i==3 else -1,5 if i==3 else -1,value=int(i==3))
        need(pq.exec(a,"SELECT pgagent_native.check_offer(payload,$1::bytea,-1,-1) FROM pgagent_native.k06_input WHERE octet_length(payload)=1048576",[large.binding],binary=(0,))==[["0"]],"TOASTED_VALID")
        pq.exec(a,"SELECT pgagent_native.check_offer(payload,$1::bytea,-1,-1) FROM pgagent_native.k06_input WHERE octet_length(payload)>1048576",[large.binding],binary=(0,),expected="22023")
        checks.update({"0":1,"22023":1})
        for sql in ("UPDATE pgagent_native.k06_guard SET n=18", "CREATE TABLE pgagent_native.nope (a int)",
                    "CREATE SCHEMA nope", "CREATE TEMP TABLE nope(a int)","CREATE TABLE public.nope(a int)"):
            pq.exec(b,sql,expected="42501"); checks["42501"]+=1; same(0)
        need(pq.scalar(a,"SELECT n::text FROM pgagent_native.k06_guard")=="17","PROTECTED_ROW_CHANGED")
        def abi(raw,index,*,expected=None,value=None):
            out=pq.exec(b,"SELECT k06_test.abi($1::bytea,$2::integer)",[raw,index],binary=(0,),expected=expected)
            if expected=="22000": need(out=="fixture native trap 4","ACTUAL_BOUNDS_TRAP")
            elif not expected: need(out==[[str(value)]],"FIXTURE_VALUE")
            checks[expected or str(value)]+=1
        if fixture:
            for raw,idx,value in ((b"",0,0),(b"\x00\x29",0,41),(b"\x01\x49",0,73)):
                abi(raw,idx,value=value)
            loaded(b,"k06_abi.dylib",root/"fixture-lib/k06_abi.dylib")
            for raw,idx in ((b"\x00",0),(b"\x02\x29",0),(b"\x00\x49",0),(b"\x00\x29",-1)):
                abi(raw,idx,expected="22023")
        pq.exec(b,"BEGIN")
        for i in range(30):
            pq.exec(b,"SAVEPOINT local_check")
            if fixture and i%2: abi(b"\x00\x29",1,expected="22000")
            else: check("savepoint-refusal",full,0,5,expected="22023")
            same(3)  # PQTRANS_INERROR
            pq.exec(b,"ROLLBACK TO SAVEPOINT local_check"); same(2)
            if fixture and i%2: abi(b"",0,value=0)
            check("savepoint-zero",empty,-1,-1,value=0)
            check("savepoint-match",full,0,0,value=1)
            pq.exec(b,"RELEASE SAVEPOINT local_check")
        pq.exec(b,"COMMIT"); same(0)
        pq.exec(b,"BEGIN")
        if fixture: abi(b"",1,expected="22000")
        else: check("outer-refusal",full,0,5,expected="22023")
        same(3); pq.exec(b,"ROLLBACK"); same(0)
        if fixture: abi(b"\x01\x49",0,value=73)
        check("outer-zero",empty,-1,-1,value=0); check("outer-positive",full,0,0,value=1); same(0)
        need(pq.scalar(a,"SELECT n::text FROM pgagent_native.k06_guard")=="17","PROTECTED_ROW_CHANGED")
        return {"postgres_version_num":180004,"libpq_version_num":pq.libVersion(),"extension_version":VERSION,
                "fixture_enabled":fixture,"module_path_verified":True,"socket":"unix-private","scram_required":True,
                "install_login_closed":True,"missing_module_refused":"58P01","savepoint_rounds":30,"outer_rollback":True,"same_backend":True,
                "protected_row_unchanged":True,"sql_outcomes":dict(checks),"toast_limits":True}
    finally:
        for c in reversed(pipes): pq.finish(c)
        if server is not None:
            if server.poll() is None:
                pidfile=data/"postmaster.pid"
                if pidfile.is_file():
                    values=pidfile.read_text().splitlines()
                    need(values[0]==str(server.pid) and values[1]==str(data),"POSTMASTER_OWNERSHIP_UNVERIFIED")
                server.send_signal(signal.SIGINT)
            need(server.wait(timeout=15)==0 and not (data/"postmaster.pid").exists() and not socket_file.exists(),"POSTMASTER_NOT_CLEAN")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pgembed-source",type=Path,required=True); p.add_argument("--kit",type=Path); p.add_argument("--source",type=Path)
    p.add_argument("--output-parent",type=Path); p.add_argument("--scratch-parent",type=Path); p.add_argument("--calibrate",action="store_true")
    a=p.parse_args()
    report={"schema":"v30-k0-6-native-gate-v1","not_run":NOT_RUN}
    try:
        os.umask(0o077)
        manifest,bundle,base,bridge,std,cbor,pins,names,clang=inputs(a)
        scratch_parent=k05.private_scratch_parent(a.scratch_parent)
        expected=None
        if not a.calibrate:
            ref=manifest["extensions"]["k0_6_extension"]
            need(ref["schema"]=="v30-k0-6-native-ref-v1" and ROOT/ref["path"]==INSTALL and k02.sha(INSTALL)==ref["sha256"],"INSTALL_PIN")
            expected=json.loads(INSTALL.read_bytes())
            need(expected["schema"]=="v30-k0-6-native-install-v1" and expected["version"]==VERSION and expected["inputs"]==pins,"INSTALL_INPUT_DRIFT")
        parent=Path(tempfile.mkdtemp(prefix="k06-native-",dir=a.output_parent)).resolve()
        print(f"Private retained evidence: {parent}",file=sys.stderr,flush=True)
        gate_files=(Path(__file__),FIXTURE/"native_abi.c",FIXTURE/"native_abi.blood",Path(cases.__file__),Path(cases.ref.__file__))
        gate_inputs={p.resolve().relative_to(ROOT).as_posix():k02.sha(p) for p in gate_files}
        manifest_sha=k02.sha(k05.MANIFEST)
        observations=[]; products=[]
        for i in (1,) if a.calibrate else (1,2):
            stage=parent/str(i)
            overlay,inventory=build(stage,bundle,bridge,std,cbor,pins,names,clang)
            if expected: need(expected["artifacts"]=={k:v for k,v in inventory.items() if k!="test_fixture"},"INSTALL_ARTIFACT_DRIFT")
            products.append(inventory)
            observed={kind:pg_round(stage,bundle,overlay,fixture=enabled,scratch_parent=scratch_parent)
                      for kind,enabled in (("product",False),("fixture",True))}
            need(all(k02.sha(overlay/"lib"/n)==want for n,want in inventory["modules"].items()) and
                 all(k02.sha(overlay/"extension"/n)==want for n,want in inventory["control"].items()),"LOADED_OVERLAY_DRIFT")
            observed["cleanup_verified"]=True
            observations.append(observed)
            (stage/"semantic.json").write_bytes(encode(observed))
        need(all(p==products[0] for p in products) and all(o==observations[0] for o in observations),"ROUND_DRIFT")
        need(all(k02.sha(bundle/p)==want for p,want in base["artifacts"].items()),"PG_PREFIX_DRIFT")
        need(k02.sha(k05.MANIFEST)==manifest_sha and
             all(k02.sha(ROOT/n)==want for n,want in (pins["sources"] | gate_inputs).items()),"SOURCE_DRIFT")
        report.update(status="calibrated" if a.calibrate else "pass", rounds=len(observations), inputs=pins,
                      artifacts=products[0], observations=observations[0], manifest_sha256=manifest_sha,gate_inputs=gate_inputs)
    except (k02.GateError,k05.GateError,ValueError,KeyError,OSError,subprocess.SubprocessError) as err:
        report.update(status="fail",failure=str(err) if type(err) in {ValueError,k05.GateError} else getattr(err,"code",type(err).__name__))
    print(encode(report).decode(),end="")
    return int(report["status"] not in {"calibrated","pass"})


if __name__=="__main__":
    raise SystemExit(main())
