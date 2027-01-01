#!/usr/bin/env python3
"""K0.7 cold bridge stage. A passing slice is not a passing integrated K0.7 gate."""
from __future__ import annotations

import argparse
import errno
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[3]
SELF = Path(__file__).resolve()
SANDBOX = Path("/usr/bin/sandbox-exec")
UNIX_PARENT = Path("/private/tmp")
EXTENSIONS = {
    "k0_3_frames": ("v30-k0-3-frame-ref-v1", (("profile", "profile_sha256"), ("vectors", "vectors_sha256"))),
    "k0_4_engine": ("v30-k0-4-engine-ref-v1", (("lock", "lock_sha256"), ("profile", "profile_sha256"))),
    "k0_5_pg": ("v30-k0-5-pg-ref-v1", (("path", "sha256"),)),
    "k0_6_extension": ("v30-k0-6-native-ref-v1", (("path", "sha256"),)),
}
NOT_RUN = ["k0_2_to_k0_6_integrated_gates", "wasmtime_source_rebuild", "integrated_rejection_matrix",
           "self_host_fixed_point", "full_extension_distribution", "instance_reuse", "recovery", "k1"]


class Refusal(Exception):
    pass


def need(ok, code):
    if not ok:
        raise Refusal(code)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode() + b"\n"


def relpath(name):
    need(type(name) is str and all(c not in name for c in ("\\", "\0", "\n", "\r")) and
         all(part not in ("", ".", "..") for part in name.split("/")), "PATH_INVALID")
    return PurePosixPath(name)


def file_at(root, name):
    p = root / relpath(name)
    need(p.resolve() == p and p.is_file(), "INPUT_MISSING_OR_LINK")
    return p


def verified(root, name, want, rows):
    need(type(want) is str and re.fullmatch(r"[0-9a-f]{64}", want), "PIN_INVALID")
    p = file_at(root, name)
    need(sha(p) == want and rows.get(name, want) == want, "INPUT_DRIFT")
    rows[name] = want
    return p


def contract_inputs(root):
    manifest_path = file_at(root, "v30/contracts/manifest.toml")
    doc = tomllib.loads(manifest_path.read_text())
    need(set(doc["extensions"]) == set(EXTENSIONS), "CONTRACT_EXTENSION_SET")
    rows = {"v30/contracts/manifest.toml": sha(manifest_path)}
    wit, expected = doc["wit"], doc["expected"]
    for rec in (wit, expected):
        verified(root, rec["path"], rec["sha256"], rows)
    vecs = doc["vectors"]
    need([v["id"] for v in vecs] == [f"decision-{i:02d}" for i in range(1, 17)], "DECISION_VECTOR_SET")
    for rec in vecs:
        verified(root, rec["path"], rec["sha256"], rows)
    for key, (schema, keys) in EXTENSIONS.items():
        ref = doc["extensions"][key]
        need(set(ref) == {"schema", *(k for pair in keys for k in pair)} and ref["schema"] == schema, "EXTENSION_PIN")
        for p, h in keys:
            verified(root, ref[p], ref[h], rows)
    frame = doc["extensions"]["k0_3_frames"]
    vectors = file_at(root, frame["vectors"])
    frames = json.loads(vectors.read_bytes())["positive"]
    for rec in frames.values():
        if "wire_hex_path" in rec:
            n = str(vectors.parent.relative_to(root) / relpath(rec["wire_hex_path"]))
            p = file_at(root, n)
            raw = bytes.fromhex(p.read_text())
            need(p.read_bytes() == raw.hex().encode() + b"\n" and len(raw) == rec["bytes"] and
                 hashlib.sha256(raw).hexdigest() == rec["sha256"] and
                 hashlib.sha256(b"pgagent:v30:point.binding:v1\0" + raw).hexdigest() == rec["binding"], "FRAME_GOLDEN_DRIFT")
            rows[n] = sha(p)
    recipe = file_at(root, doc["build"]["lock_path"])
    lock = tomllib.loads(recipe.read_text())
    need(set(lock) == {"schema", "compiler", "seed", "guest", "contract", "build", "tools", "policies", "resources", "provenance", "integrity"}
         and lock["schema"] == "v30-vigoo-build-lock-v1", "BUILD_LOCK_SCHEMA")
    body = {k: v for k, v in lock.items() if k != "integrity"}
    need(hashlib.sha256(encode(body).rstrip(b"\n")).hexdigest() == lock["integrity"]["inputs_sha256"], "BUILD_LOCK_INTEGRITY")
    need(lock["contract"]["wit_sha256"] == wit["sha256"] and lock["contract"]["manifest_path"] == "v30/contracts/manifest.toml", "WIT_PIN")
    rows[recipe.relative_to(root).as_posix()] = sha(recipe)
    need(set(lock["policies"]) == {"direct", "review"}, "POLICY_SET")
    for rec in lock["policies"].values():
        verified(root, rec["path"], rec["sha256"], rows)
    native = json.loads(file_at(root, doc["extensions"]["k0_6_extension"]["path"]).read_bytes())
    for p, h in native["inputs"]["sources"].items():
        verified(root, p, h, rows)
    return lock, rows


def child_env(home, tmp):
    return {"HOME":str(home), "TMPDIR":str(tmp), "PATH":"/usr/bin:/bin:/usr/sbin:/sbin", "LC_ALL":"C", "TZ":"UTC",
            "BLOOD_OFFLINE":"1", "BLOOD_TOOLCHAIN":"local", "CARGO_NET_OFFLINE":"true", "RUSTUP_AUTO_INSTALL":"0",
            "GIT_ALLOW_PROTOCOL":"", "GIT_NO_LAZY_FETCH":"1", "GIT_NO_REPLACE_OBJECTS":"1", "GIT_CONFIG_NOSYSTEM":"1",
            "GIT_CONFIG_GLOBAL":"/dev/null", "GIT_TERMINAL_PROMPT":"0"}


def deny_socket(family, kind, host):
    number = 0
    for method, port in (("bind",0),("connect",9)):
        try:
            with socket.socket(family, kind) as sock:
                sock.settimeout(1)
                getattr(sock, method)((host, port))
        except OSError as e:
            need(e.errno in {errno.EACCES,errno.EPERM}, "NETWORK_POLICY_NOT_PROVED")
        else:
            raise Refusal("NETWORK_POLICY_NOT_PROVED")
        number += 1
    return number


def witness(allowed, outside):
    count = sum(deny_socket(f, k, host) for f, host in ((socket.AF_INET,"127.0.0.1"),(socket.AF_INET6,"::1"))
                for k in (socket.SOCK_STREAM, socket.SOCK_DGRAM))
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(str(outside / "forbidden"))
        except OSError as e:
            need(e.errno in {errno.EACCES, errno.EPERM}, "UNIX_SCOPE_UNVERIFIED")
        else:
            raise Refusal("UNIX_SCOPE_UNVERIFIED")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server, socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        path = str(allowed / "witness.sock")
        server.settimeout(1); client.settimeout(1)
        server.bind(path); server.listen(1); client.connect(path)
        peer, _ = server.accept()
        with peer:
            peer.settimeout(1); client.sendall(b"k07"); need(peer.recv(3)==b"k07", "UNIX_WITNESS_FAILED")
    return {"inet_denials":count, "private_unix":True, "outside_unix_denied":True}


def offline_profile(path):
    a = json.dumps(str(path))
    return ("(version 1)\n(allow default)\n(deny network*)\n"
            f"(allow network* (local unix-socket (subpath {a})))\n"
            f"(allow network-outbound (remote unix-socket (subpath {a})))\n")


def attest(root):
    """Probe ordinary direct children and their descendants, under this recipe's profile."""
    need(SANDBOX.is_file(), "OS_OFFLINE_GUARD_UNAVAILABLE")
    allowed = Path(tempfile.mkdtemp(dir=UNIX_PARENT, prefix="pg30-k07-")).resolve()
    outside = Path(tempfile.mkdtemp(dir=UNIX_PARENT, prefix="pg30-k07-denied-")).resolve()
    for d in (allowed, outside):
        need(d.parent == UNIX_PARENT and stat.S_IMODE(d.stat().st_mode) == 0o700, "UNIX_ROOT_INVALID")
    profile = root / "offline.sb"
    profile.write_text(offline_profile(allowed))
    (root / "unix-private-locations.txt").write_text(f"{allowed}\n{outside}\n")
    env = child_env(root / "home", root / "tmp")
    result = execute([SANDBOX, "-f", profile, Path(sys.executable).resolve(), "-B", SELF,
                      "--witness-descendant", allowed, outside], root, env, "OS_OFFLINE_GUARD", timeout=20)
    proof = json.loads(result)
    need(proof == {"inet_denials":8, "private_unix":True, "outside_unix_denied":True}, "OS_OFFLINE_GUARD")
    return profile, proof


def execute(argv, cwd, env, label, data=None, timeout=600):
    try:
        proc = subprocess.run(argv, cwd=cwd, env=env, input=data, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        with (cwd / (label+".log")).open("xb") as out:
            out.write((e.stdout or b"") + (e.stderr or b""))
        raise Refusal(label+"_TIMEOUT") from None
    with (cwd / (label+".log")).open("xb") as out:
        out.write(proc.stderr if data is not None else proc.stdout + proc.stderr)
    need(proc.returncode==0,label+"_FAILED")
    return proc.stdout


def unpack_git(source, commit, members, dest, work, env, sandbox, label):
    need(re.fullmatch(r"[0-9a-f]{40}",commit), "COMMIT_PIN")
    cmd=[SANDBOX, "-f", sandbox, "/usr/bin/git", "-C", source, "--no-replace-objects"]
    execute([*cmd,"cat-file","-e",commit+"^{commit}"],work,env,label+"_COMMIT")
    listing=execute([*cmd,"ls-tree","-r","-z",commit,"--",*members],work,env,label+"_TREE")
    rows={}
    for entry in listing.split(b"\0")[:-1]:
        meta, raw_name=entry.split(b"\t",1)
        mode, kind, oid=meta.split(b" ")
        name=str(relpath(raw_name.decode()))
        need(mode in (b"100644",b"100755") and kind==b"blob" and re.fullmatch(rb"[0-9a-f]{40}",oid)
             and name not in rows,"GIT_TREE_MEMBER_INVALID")
        rows[name]=(mode,oid)
    need(rows and all(any(n==m or n.startswith(m+"/") for n in rows) for m in members),"GIT_CLOSURE_INCOMPLETE")
    if label=="HEAD_COMPILER":
        need(not any(n.startswith("std/") for n in rows),"BOOTSTRAP_USES_HEAD_STD")
    output=execute([*cmd,"cat-file","--batch"],work,env,label+"_BLOBS",data=b"".join(v[1]+b"\n" for v in rows.values()))
    stream=io.BytesIO(output)
    contents={}
    for name,(mode,oid) in rows.items():
        head=stream.readline().split()
        need(len(head)==3 and head[:2]==[oid,b"blob"] and head[2].isdigit(),"GIT_BLOB_UNAVAILABLE")
        n=int(head[2]); blob=stream.read(n)
        need(len(blob)==n and stream.read(1)==b"\n","GIT_BLOB_LENGTH")
        p=dest/name; p.parent.mkdir(parents=True,exist_ok=True)
        with p.open("xb") as f: f.write(blob)
        p.chmod(0o700 if mode==b"100755" else 0o600)
        contents[name]=hashlib.sha256(blob).digest()
    need(not stream.read(1),"GIT_TRAILING_OBJECTS")
    return contents


def tree_digest(rows):
    return hashlib.sha256(b"".join(n.encode()+b"\0"+rows[n] for n in sorted(rows,key=PurePosixPath))).hexdigest()


def checked_source(source):
    need(source.is_absolute() and source.resolve() == source and source.is_dir(), "SOURCE_NOT_EXACT_PATH")
    need((source/"objects").is_dir() and (source/"HEAD").is_file(), "SOURCE_NOT_BARE")
    need(not (source/"objects/info/alternates").exists() and not (source/"objects/info/http-alternates").exists()
         and not list((source/"objects/pack").glob("*.promisor")), "SOURCE_EXTERNAL_OBJECT_STORE")


def input_file(p, want):
    need(p.resolve()==p and p.is_file() and sha(p)==want,"SEED_OR_TOOL_DRIFT")


def fresh_root(parent, name=None):
    need(parent.is_absolute() and parent.resolve()==parent and parent.is_dir() and parent.is_relative_to(ROOT/"prompt-exports/v30-k0"), "PRIVATE_OUTPUT_PARENT_REQUIRED")
    st=parent.stat()
    need(st.st_uid==os.geteuid() and stat.S_IMODE(st.st_mode)==0o700,"OUTPUT_PARENT_NOT_PRIVATE")
    p=parent/name if name else Path(tempfile.mkdtemp(prefix="k07-",dir=parent))
    if name:
        need(str(relpath(name))==name and len(PurePosixPath(name).parts)==1,"ROUND_NAME")
        try:
            p.mkdir(mode=0o700)
        except FileExistsError:
            raise Refusal("ROUND_NOT_FRESH") from None
    for d in ("home","tmp","workspace"):
        (p/d).mkdir(mode=0o700)
    return p


def bridge_round(root, source, seed, lock):
    ws, home, tmp = (root / n for n in ("workspace", "home", "tmp"))
    need(all(not any(p.iterdir()) for p in (ws,home,tmp)),"ROUND_NOT_EMPTY")
    compiler=lock["compiler"]
    profile, proof=attest(root)
    env = child_env(home,tmp) | {"BLOOD_JOBS":str(compiler["bootstrap_jobs"]),"BLOOD_THREADS":str(compiler["bootstrap_threads"])}
    head=["package.blood",*(x for x in compiler["bootstrap_members"] if x!="std")]
    closure=unpack_git(source,compiler["commit"],head,ws,root,env,profile,"HEAD_COMPILER")
    pre=unpack_git(source,compiler["std_commit"],["std"],ws,root,env,profile,"PRE_STD")
    (ws/"workspace.blood").write_text("Workspace { members: "+json.dumps(compiler["bootstrap_members"])+" }\n")
    cmd=[SANDBOX,"-f",profile,seed]
    execute([*cmd,"load","--stage-only","."],ws,env,"SEED_LOAD",timeout=330)
    bridge=root/"bridge-blood"
    execute([*cmd,"build","--"+compiler["bootstrap_profile"],compiler["entry"],"-o",bridge],ws,env,"BRIDGE_BUILD",timeout=1000)
    need(bridge.is_file() and not bridge.is_symlink() and os.access(bridge,os.X_OK),"BRIDGE_OUTPUT_MISSING")
    digest=sha(bridge)
    evidence={"compiler_commit":compiler["commit"],"pre_std_commit":compiler["std_commit"],"compiler_closure_sha256":tree_digest(closure),
              "pre_std_sha256":tree_digest(pre),"bridge_sha256":digest,"bridge_pin_matches":digest==compiler["bridge_sha256"],"network":proof}
    (root/"semantic.json").write_bytes(encode(evidence))
    return evidence


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path); parser.add_argument("--seed",type=Path); parser.add_argument("--seed-archive",type=Path)
    parser.add_argument("--output-parent",type=Path); parser.add_argument("--bridge-stage",action="store_true")
    parser.add_argument("--witness-descendant",nargs=2,type=Path,help=argparse.SUPPRESS)
    parser.add_argument("--witness-leaf",nargs=2,type=Path,help=argparse.SUPPRESS)
    args=parser.parse_args()
    if args.witness_leaf:
        print(encode(witness(*args.witness_leaf)).decode(),end=""); return 0
    if args.witness_descendant:
        result=subprocess.run([sys.executable,"-B",SELF,"--witness-leaf",*args.witness_descendant],timeout=12,check=True,capture_output=True)
        sys.stdout.buffer.write(result.stdout); return 0
    report={"schema":"v30-k0-7-cold-bridge-slice-v1","full_k0_7_pass":False,"not_run":NOT_RUN,"rounds":[]}
    try:
        need(args.bridge_stage,"FULL_GATE_NOT_IMPLEMENTED")
        need(all(x is not None and x.is_absolute() for x in (args.source,args.seed,args.seed_archive,args.output_parent)),"EXPLICIT_PRIVATE_INPUTS_REQUIRED")
        os.umask(0o077)
        lock, frozen=contract_inputs(ROOT)
        checked_source(args.source)
        input_file(args.seed,lock["seed"]["executable_sha256"]); input_file(args.seed_archive,lock["seed"]["archive_sha256"])
        root=fresh_root(args.output_parent)
        print(f"Private cold-stage evidence: {root}",file=sys.stderr,flush=True)
        for num in (1,2):
            need(shutil.disk_usage(root).free >= 18*1024**3,"COLD_BRIDGE_CAPACITY")
            d=root/f"round-{num}"; d.mkdir()
            for n in ("home","tmp","workspace"): (d/n).mkdir()
            report["rounds"].append(bridge_round(d,args.source,args.seed,lock))
        need(contract_inputs(ROOT)[1]==frozen,"REPOSITORY_INPUT_DRIFT")
        input_file(args.seed,lock["seed"]["executable_sha256"]); input_file(args.seed_archive,lock["seed"]["archive_sha256"])
        need(all(r["bridge_pin_matches"] for r in report["rounds"]),"COLD_BRIDGE_PIN_MISMATCH")
        need(report["rounds"][0]==report["rounds"][1],"COLD_BRIDGE_MISMATCH")
        report.update(status="slice_pass", manifest_sha256=frozen["v30/contracts/manifest.toml"])
    except (Refusal,OSError,ValueError,KeyError,subprocess.SubprocessError) as e:
        report.update(status="slice_incomplete",failure=str(e) if isinstance(e,Refusal) else type(e).__name__)
    print(encode(report).decode(),end="")
    return 0 if report["status"]=="slice_pass" else 2


if __name__=="__main__":
    raise SystemExit(main())
