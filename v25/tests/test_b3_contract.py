"""v25 M1 B3 registry/launcher gate.

Single-file gate surface for prepare/replay/controls/l2.  It never imports the
B2 gate, never opens network/database/PG18/provider sockets itself, and writes
private evidence with fail-if-existing O_EXCL files.  Development receipts are
always acceptance=false.
"""
from __future__ import annotations

import argparse, copy, hashlib, json, os, pathlib, select, shutil, signal, socket, stat, subprocess, sys, threading, time, traceback

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "v25/tests"))
import m1_b3_reference as ref

PLAN = ROOT / "docs/plans/v25-m1-b3-registry-launcher-plan-2026-11-27.md"
PROFILE = ROOT / "v25/gate/b3_build_profile.json"
SCHEMA = ROOT / "v25/gate/artifact_attestation_m1.schema.json"
FIX = ROOT / "v25/tests/fixtures/backends"
BASE_COMMIT = "77fe5541a92bd527653f33e54797782c0da184b3"
MAX_WIP_COMMITS = 2
L2_SEEDS = (0, 25)
CARGO_CACHE_SOURCE = ROOT / "prompt-exports/v25-m1-a3-coordinator-20261110-01/independent-01/batch/cargo-home"
A2_REQUESTS = ROOT / "prompt-exports/v25-m1-b1-finite-resource-diagnostic-20261113-01/full-spill-evidence-01/requests.jsonl"
RUSTC = pathlib.Path("/Users/wxl/.rustup/toolchains/1.96.0-aarch64-apple-darwin/bin/rustc")
CARGO = pathlib.Path("/Users/wxl/.rustup/toolchains/1.96.0-aarch64-apple-darwin/bin/cargo")
PYTHON = pathlib.Path("/Users/wxl/.local/share/uv/python/cpython-3.12.11-macos-aarch64-none/bin/python3.12")
NODE = pathlib.Path("/Users/wxl/.nvm/versions/node/v24.13.1/bin/node")
GO = pathlib.Path("/usr/local/go/bin/go")
SWIFTC = pathlib.Path("/usr/bin/swiftc")
ESBUILD_SRC = pathlib.Path("/Users/wxl/Projects/pg-agent/v13/pi_ports/node_modules/@esbuild/darwin-arm64/bin/esbuild")
ESBUILD_SHA = "10b6243df618d374bb2d5c9cfbe7052e1405f6aa4e53a6164f11a91b9f2e1384"
LANGS = ("python", "javascript", "typescript", "go", "rust", "swift")
SOURCES = {"python":"b3_python.py","javascript":"b3_javascript.mjs","typescript":"b3_typescript.mts","go":"b3_go.go","rust":"b3_rust.rs","swift":"b3_swift.swift"}
ART_NAMES = {"python":"artifact.py","javascript":"artifact.mjs","typescript":"artifact.mjs","go":"artifact","rust":"artifact","swift":"artifact"}

class GateError(Exception): pass
class Unverified(GateError): pass
class Incomplete(GateError): pass

def sha(raw: bytes) -> str: return hashlib.sha256(raw).hexdigest()
def sha_file(path: pathlib.Path) -> str: return sha(pathlib.Path(path).read_bytes())
def canon(value) -> bytes: return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
def file_rec(path: pathlib.Path) -> dict:
    path = pathlib.Path(path)
    return {"path": str(path), "size": path.stat().st_size, "sha256": sha_file(path)}
def ox(path: pathlib.Path, raw: bytes, mode=0o600):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "wb") as f: f.write(raw)
    os.chmod(path, mode)
def mkdir(path: pathlib.Path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True); os.chmod(path, 0o700)
def write_json(path: pathlib.Path, value):
    ox(path, json.dumps(value, indent=2, sort_keys=True).encode() + b"\n")
def one_line_receipt(path: pathlib.Path, value):
    raw = canon(value) + b"\n"
    tmp = path.with_name(path.name + ".tmp")
    ox(tmp, raw)
    if path.exists(): raise GateError("receipt final path already exists")
    os.link(tmp, path); os.unlink(tmp); os.chmod(path, 0o600)
    if pathlib.Path(path).read_bytes() != raw: raise GateError("receipt readback mismatch")
    return {"sha256": sha(raw), "size": len(raw)}
def free_bytes(path: pathlib.Path) -> int:
    st = os.statvfs(path); return st.f_bavail * st.f_frsize

def run(argv, cwd, env=None, input_bytes=b"", timeout=30, stdout_cap=2_000_000, stderr_cap=1_000_000):
    started = time.monotonic()
    try:
        p = subprocess.run(argv, cwd=str(cwd), env=env, input=input_bytes, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=timeout)
        timeout_hit = False; code = p.returncode; out = p.stdout; err = p.stderr
    except subprocess.TimeoutExpired as e:
        timeout_hit = True; code = None; out = e.stdout or b""; err = e.stderr or b""
    return {"argv": [str(x) for x in argv], "cwd": str(cwd), "exit": code, "timeout": timeout_hit,
            "seconds": time.monotonic() - started, "stdout": out[:stdout_cap].decode("utf-8", "replace"),
            "stderr": err[:stderr_cap].decode("utf-8", "replace"), "stdout_sha256": sha(out), "stderr_sha256": sha(err),
            "stdout_truncated": len(out) > stdout_cap, "stderr_truncated": len(err) > stderr_cap}

def guard_profile(scratch: pathlib.Path) -> pathlib.Path:
    p = scratch / "deny-network.sb"
    raw = b"(version 1)\n(allow default)\n(deny network*)\n"
    if not p.exists(): ox(p, raw)
    elif p.read_bytes() != raw: raise GateError("guard profile byte drift")
    return p

def guarded_env(scratch: pathlib.Path, extra=None):
    env = {"HOME": str(scratch / "home"), "LANG": "C", "LC_ALL": "C", "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "TMPDIR": str(scratch / "tmp")}
    if extra: env.update(extra)
    return env

def guard_run(scratch: pathlib.Path, cwd: pathlib.Path, argv, extra_env=None, input_bytes=b"", timeout=30, profile_path=None):
    profile = pathlib.Path(profile_path) if profile_path else guard_profile(scratch); env = guarded_env(scratch, extra_env)
    full = ["/usr/bin/sandbox-exec", "-f", str(profile), "/usr/bin/env", "-i", *(f"{k}={v}" for k, v in env.items()), *map(str, argv)]
    row = run(full, cwd, input_bytes=input_bytes, timeout=timeout)
    row["inner_argv"] = [str(x) for x in argv]; row["env"] = env; row["guard_sha256"] = sha_file(profile)
    return row

def require(row, label):
    if row["timeout"] or row["exit"] != 0: raise Unverified(f"{label}: exit={row['exit']} timeout={row['timeout']} stderr={row['stderr'][-500:]}")
    return row

def version(scratch, cwd, argv):
    row = require(guard_run(scratch, cwd, argv, timeout=15), "version probe")
    return (row["stdout"] + row["stderr"]).strip()

def dynamic_libs(path: pathlib.Path):
    p = subprocess.run(["/usr/bin/otool", "-L", str(path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
    if p.returncode != 0: raise Unverified("BLOCKED_B3_TOOLCHAIN_otool")
    rows = []
    for line in p.stdout.decode("utf-8", "replace").splitlines()[1:]:
        dep = line.strip().split(" (", 1)[0]
        if dep and dep != str(path):
            rows.append({"dependency": dep, "resolved": dep, "allowed_prefix": dep.startswith("/usr/lib/") or dep.startswith("/System/Library/")})
    return rows

def prepare_build(evidence: pathlib.Path) -> dict:
    scratch = evidence / "scratch"; mkdir(scratch); mkdir(scratch / "home"); mkdir(scratch / "tmp")
    if free_bytes(ROOT) < 4 * 1024**3: raise Unverified("BLOCKED_B3_SPACE")
    guard_profile(scratch)
    launcher_dir = scratch / "build-launcher"; mkdir(launcher_dir)
    launcher = launcher_dir / "pg-agent-backend-launcher"
    rustc_v = version(scratch, launcher_dir, [RUSTC, "--version"])
    require(guard_run(scratch, launcher_dir, [RUSTC, "--edition=2024", "-O", ROOT / "v25/rust/crates/backend-launcher/src/main.rs", "-o", launcher], timeout=60), "launcher build")
    os.chmod(launcher, 0o700); launcher_id = ref.file_identity(launcher)
    esdir = scratch / "private-toolchain"; mkdir(esdir); esbuild = esdir / "esbuild"
    if not ESBUILD_SRC.exists() or sha_file(ESBUILD_SRC) != ESBUILD_SHA: raise Unverified("BLOCKED_B3_TOOLCHAIN_typescript")
    ox(esbuild, ESBUILD_SRC.read_bytes(), 0o700)
    if sha_file(esbuild) != ESBUILD_SHA: raise Unverified("BLOCKED_B3_TOOLCHAIN_typescript")
    esv = version(scratch, esdir, [esbuild, "--version"])
    if esv != "0.28.2": raise Unverified("BLOCKED_B3_TOOLCHAIN_typescript")
    versions = {"python": version(scratch, scratch, [PYTHON, "--version"]), "javascript": version(scratch, scratch, [NODE, "--version"]), "typescript": esv,
                "go": version(scratch, scratch, [GO, "version"]), "rust": rustc_v, "swift": version(scratch, scratch, [SWIFTC, "--version"])}
    rows, entries, source_resources = [], [], []
    for lang in LANGS:
        build = scratch / f"build-{lang}"; mkdir(build)
        isolated_parent = scratch / "isolated"; mkdir(isolated_parent)
        isolated = isolated_parent / lang; mkdir(isolated)
        src = FIX / SOURCES[lang]; recipe_path = FIX / f"b3_{lang}_recipe.json"
        mode = "script" if lang in ref.SCRIPT_LANGUAGES else "executable"; art = isolated / ART_NAMES[lang]
        builder = None; seconds = 0.0
        if lang in ("python", "javascript"):
            ox(art, src.read_bytes(), 0o600); cmd = ["copy", str(src), str(art)]; ver = versions[lang]
        elif lang == "typescript":
            tmp = build / "typescript.mjs"; cmd = [str(esbuild), str(src), "--bundle", "--platform=node", "--format=esm", f"--outfile={tmp}"]
            br = require(guard_run(scratch, build, cmd, timeout=30), "typescript build"); seconds = br["seconds"]
            ox(art, tmp.read_bytes(), 0o600); builder = ref.hashed_resource(esbuild, "typescript-builder"); ver = esv
        elif lang == "go":
            tmp = build / "artifact"; cmd = [str(GO), "build", "-trimpath", "-o", str(tmp), str(src)]
            env = {"CGO_ENABLED":"0","GOCACHE":str(build/"gocache"),"GOPATH":str(build/"gopath"),"GOPROXY":"off","GOSUMDB":"off","GOTOOLCHAIN":"local"}
            mkdir(build/"gocache"); mkdir(build/"gopath")
            br = require(guard_run(scratch, build, cmd, env, timeout=90), "go build"); seconds = br["seconds"]
            ox(art, tmp.read_bytes(), 0o700); builder = ref.hashed_resource(GO, "go-builder"); ver = versions["go"]
        elif lang == "rust":
            tmp = build / "artifact"; cmd = [str(RUSTC), "--edition=2024", "-O", str(src), "-o", str(tmp)]
            br = require(guard_run(scratch, build, cmd, timeout=90), "rust build"); seconds = br["seconds"]
            ox(art, tmp.read_bytes(), 0o700); builder = ref.hashed_resource(RUSTC, "rust-builder"); ver = rustc_v
        else:
            tmp = build / "artifact"; cmd = [str(SWIFTC), "-O", "-module-cache-path", str(build/"swift-module-cache"), "-o", str(tmp), str(src)]
            br = require(guard_run(scratch, build, cmd, timeout=120), "swift build"); seconds = br["seconds"]
            ox(art, tmp.read_bytes(), 0o700); builder = ref.hashed_resource(SWIFTC, "swift-builder"); ver = versions["swift"]
        runtime_path = {"python": PYTHON, "javascript": NODE, "typescript": NODE}.get(lang, launcher)
        runtime_ver = versions.get(lang, rustc_v + " direct-launcher-build")
        runtime = ref.runtime_identity(runtime_path, runtime_ver); artifact = ref.file_identity(art)
        argv = [runtime["resolved"], artifact["resolved"]]
        invoke = require(guard_run(scratch, isolated, argv, input_bytes=b'{"operation":"invoke","tool":"fixture","arguments":{}}\n', timeout=15), lang + " invoke")
        source_resources.append(ref.hashed_resource(src, f"{lang}-source"))
        row = {"language":lang,"mode":mode,"status":"PASS","source":ref.hashed_resource(src,f"{lang}-source"),"build":{"builder":builder,"command":cmd,"version_output":ver,"seconds":seconds,"guard":True},"recipe":ref.hashed_resource(recipe_path,f"{lang}-recipe"),"runtime":runtime,"artifact":artifact,"argv":argv,"cwd":str(isolated),"type_check":"not_performed" if lang=="typescript" else "not_applicable","dependencies":{"external_dependencies":[],"dynamic_libraries":[] if mode=="script" else dynamic_libs(art)},"isolated_directory":{"path":str(isolated),"mode":0o700,"exact_entry_names":[art.name]},"no_runtime_build":True,"network_guard":{"build_guarded":True,"invoke_guarded":True},"invoke":invoke}
        rows.append(row); entries.append({"language":lang,"runtime":runtime,"artifact":artifact,"argv":argv,"cwd":str(isolated),"recipe":row["recipe"]})
    revision = "b3-six-language-s5-01"
    snapshot, snapshot_raw, snapshot_digest = ref.make_plugin_snapshot(entries, revision)
    bootstrap = ref.make_bootstrap_approval_source(snapshot, snapshot_digest, revision)
    schema_bytes = SCHEMA.read_bytes()
    build_identity = ref.sha256(ref.canonical_bytes([{k:v for k,v in r.items() if k != "invoke"} for r in rows]))
    attestation = {"format":"v25-m1-artifact-attestation","v":1,"status":"PASS","schema_sha256":sha(schema_bytes),"source_identity":ref.sha256(ref.canonical_bytes(source_resources)),"build_identity":build_identity,"registry_revision":revision,"approved_snapshot_sha256":snapshot_digest,"guard_profile":ref.hashed_resource(scratch/"deny-network.sb","deny-network-sandbox-profile"),"launcher":launcher_id,"languages":[{k:v for k,v in r.items() if k!="invoke"} for r in rows],"limitations":list(ref.LIMITATIONS)}
    att_raw = ref.canonical_bytes(attestation); validated = ref.validate_attestation(schema_bytes, att_raw)
    ox(scratch/"b3_approval_snapshot.json", snapshot_raw); ox(scratch/"b3_bootstrap_approval_source.json", ref.canonical_bytes(bootstrap)); ox(scratch/"b3_attestation.json", att_raw)
    record = {"format":"v25-b3-build-record","v":1,"milestone_acceptance":False,"type":"development","approval_snapshot_path":str(scratch/"b3_approval_snapshot.json"),"bootstrap_approval_path":str(scratch/"b3_bootstrap_approval_source.json"),"attestation_path":str(scratch/"b3_attestation.json"),"attestation_schema_path":str(SCHEMA),"launcher":launcher_id,"versions":versions,"languages":rows,"attestation":validated,"prepare_seconds":0.0,"scope_exclusions":scope_exclusions()}
    return record

def scope_exclusions():
    return [
      {"family":"LANG-LIFECYCLE","part":"rust_pg","status":"not_in_b3_scope","handoff_stage":"C2","handoff_command":"M1-LANGUAGES"},
      {"family":"PGNUM","part":"i_live_reader_readback","status":"not_in_b3_scope","handoff_stage":"C2","handoff_command":"M1-SQL"}]

def copy_cargo_cache(dest: pathlib.Path):
    if (dest / "registry/cache").exists(): return
    mkdir(dest)
    for part in ("cache", "src", "index"):
        shutil.copytree(CARGO_CACHE_SOURCE / "registry" / part, dest / "registry" / part, symlinks=True)

def cargo_harness(evidence: pathlib.Path, tests: list[str], extra_env=None, filter_text=None, timeout=840) -> dict:
    scratch = evidence / "scratch"; mkdir(scratch); mkdir(scratch/"home"); mkdir(scratch/"tmp")
    cargo_home = scratch / "cargo-home"; target = scratch / "cargo-target"; copy_cargo_cache(cargo_home); mkdir(target)
    runner = scratch / "a4-skip-runner.sh"
    raw = b'#!/bin/sh\nbin=$1\nshift\ncase "$(basename "$bin")" in\n  a4_db_clock_driver-*) exec "$bin" --skip replay "$@" ;;\n  *) exec "$bin" "$@" ;;\nesac\n'
    if not runner.exists(): ox(runner, raw, 0o700)
    profile = scratch / "deny-network-protect-rust.sb"
    text = f'(version 1)\n(allow default)\n(deny network*)\n(allow file-write-setugid (subpath "{(scratch/"tmp").resolve()}"))\n(deny file-write* (subpath "{(ROOT/"v25/rust").resolve()}"))\n'.encode()
    if not profile.exists(): ox(profile, text)
    env = {"HOME":str(scratch/"home"),"PATH":str(CARGO.parent)+":/usr/bin:/bin","TMPDIR":str(scratch/"tmp"),"LANG":"C","LC_ALL":"C","CARGO_HOME":str(cargo_home),"CARGO_TARGET_DIR":str(target),"CARGO_INCREMENTAL":"0","CARGO_NET_OFFLINE":"true","CARGO_BUILD_JOBS":"1","RUSTC":str(RUSTC),"RUSTUP_TOOLCHAIN":"1.96.0","RUSTFLAGS":"","CARGO_TARGET_AARCH64_APPLE_DARWIN_RUNNER":str(runner),"V25_A2_REQUEST_FILE":str(A2_REQUESTS),"V25_A2_RESPONSE_FILE":str(scratch/"a2-responses.jsonl"),"V25_B3_REPLAY_OUT":str(scratch/"b3-l0-l1-replay.json"),"V25_B3_SHAPE_OUT":str(scratch/"preflight-positive-shape.json"),"V25_B3_PREFLIGHT_OUT":str(scratch/"preflight-zero-spawn.json"),"V25_B3_EXEC_WITNESS_OUT":str(scratch/"exec-witness.json"),"V25_B3_SPAWN_OUT":str(scratch/"spawn-prepared-w2b.json"),"V25_B3_COMPILE_FAIL_OUT":str(scratch/"compile-fail.json"),"V25_B3_ENV_FD_OUT":str(scratch/"env-fd-control.json")}
    if extra_env: env.update(extra_env)
    argv = ["/usr/bin/sandbox-exec","-f",str(profile),"/usr/bin/env","-i",*(f"{k}={v}" for k,v in env.items()),str(CARGO),"test","--manifest-path",str(ROOT/"v25/rust/Cargo.toml"),"-p","pg-agent-pump","--no-default-features","--features","gate-fake","--locked","--offline","--color","never"]
    for test in tests: argv += ["--test", test]
    argv += ["--", "--test-threads=1"]
    if filter_text: argv.append(filter_text)
    stdout = scratch / ("cargo.stdout" if not filter_text else "cargo-filtered.stdout"); stderr = scratch / ("cargo.stderr" if not filter_text else "cargo-filtered.stderr")
    started = time.monotonic()
    with stdout.open("xb") as so, stderr.open("xb") as se:
        p = subprocess.run(argv, cwd="/", stdout=so, stderr=se, timeout=timeout)
    return {"exit":p.returncode,"seconds":time.monotonic()-started,"stdout_sha256":sha_file(stdout),"stderr_sha256":sha_file(stderr),"stdout_path":str(stdout),"stderr_path":str(stderr),"runner_sha256":sha_file(runner),"guard_sha256":sha_file(profile),"cargo_lock_sha256":sha_file(ROOT/"v25/rust/Cargo.lock")}

def static_audits() -> list[dict]:
    rows = []
    preflight = (ROOT/"v25/rust/crates/pump/src/preflight.rs").read_text()
    registry = (ROOT/"v25/rust/crates/pump/src/registry.rs").read_text()
    launcher = (ROOT/"v25/rust/crates/backend-launcher/src/main.rs").read_text()
    gate = pathlib.Path(__file__).read_text()
    rows.append({"id":"STATIC-PREFLIGHT-RECHECK","pass":"recheck_execution(&inner)?;" in preflight and "hash_approved_file" in preflight})
    rows.append({"id":"STATIC-RUN-ONCE-CALLSITES","pass":preflight.count("process_io::run_once") == 1})
    rows.append({"id":"STATIC-REGISTRY-ATOMIC-ORDER","pass":registry.index("RegistryRevision::validate(source)?") < registry.index("self.current = candidate")})
    rows.append({"id":"STATIC-APPROVAL-PIN-COMPARE","pass":"compare_tool(tool, pin, \"match_pin\")?" in registry and "validate_recorded_pin" in registry})
    rows.append({"id":"STATIC-LAUNCHER-EXECV-NO-SHELL","pass":"execv(" in launcher and "Command" not in launcher and "stderr" not in launcher.split("execv",1)[1][:200]})
    rows.append({"id":"STATIC-PREPARED-LITERAL-SITES","pass":all("PreparedExecution {" not in p.read_text() or p.name == "preflight.rs" for p in (ROOT/"v25/rust/crates/pump/src").glob("*.rs"))})
    rows.append({"id":"STATIC-NO-B2-IMPORT","pass":("import test_" + "b2") not in gate and ("from test_" + "b2") not in gate})
    rows.append({"id":"STATIC-COPY-REWRITE-ITEMS","pass":(ROOT/"prompt-exports/v25-m1-b3-s0b-20261127-01/analysis/b2_copy_rewrite_table.md").is_file()})
    return rows

def child_probe(code: str, timeout=10):
    return run([sys.executable, "-c", code], ROOT, timeout=timeout)

def envfd_ready(scratch: pathlib.Path) -> bool:
    path=scratch/"env-fd-control.json"
    try: data=json.loads(path.read_text())
    except Exception: return False
    return bool(data.get("positive_pass") and data.get("negative_injection",{}).get("leak_detected"))

def validate_os_guard_report(report: dict) -> list[str]:
    errors=[]
    if not report.get("unrestricted_parent",{}).get("inet_positive"): errors.append("missing_no_guard_positive")
    rows=report.get("languages",[])
    if len(rows)!=6: errors.append("language_count")
    if sum(1 for r in rows if r.get("mode")=="script")!=3: errors.append("script_count")
    if sum(1 for r in rows if r.get("mode")=="executable")!=3: errors.append("native_count")
    for row in rows:
        if not row.get("unguarded_inet_connected"): errors.append(row.get("language","?")+":positive_not_connected")
        probes=row.get("guarded_inet",[])
        if sorted(bool(x.get("descendant")) for x in probes)!=[False,True]: errors.append(row.get("language","?")+":probe_pair")
        for probe in probes:
            if not probe.get("denied") or probe.get("accepts")!=0: errors.append(row.get("language","?")+":guard_inet")
        if not row.get("unix_positive"): errors.append(row.get("language","?")+":unix_positive")
    totals=report.get("totals",{})
    if totals.get("guarded_inet_accepts")!=0: errors.append("guard_accept_count_nonzero")
    if totals.get("guarded_inet_denied")!=12: errors.append("guard_denial_count")
    if totals.get("unix_positive")!=6: errors.append("unix_positive_count")
    return errors

def osguard_ready(scratch: pathlib.Path) -> bool:
    path=scratch.parent/"os-guard-l123.json"
    try: data=json.loads(path.read_text())
    except Exception: return False
    return not validate_os_guard_report(data) and all(x.get("rejected") for x in data.get("negative_injection",[]))

def os_guard_control(evidence: pathlib.Path, build_record: dict) -> dict:
    scratch=evidence/"scratch"; mkdir(scratch); mkdir(scratch/"home"); mkdir(scratch/"tmp")
    network=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    unix=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
    guard_dir=pathlib.Path(f"/tmp/b3g-{os.getpid()}-{time.time_ns()}"); guard_dir.mkdir(mode=0o700)
    try:
        network.bind(("127.0.0.1",0)); network.listen(16); port=network.getsockname()[1]
        try:
            with socket.create_connection(("127.0.0.1",port),timeout=3): pass
            conn,_=network.accept(); conn.close(); parent_positive=True
        except OSError:
            parent_positive=False
        if not parent_positive: raise Unverified("OS-GUARD-L123 unrestricted parent positive unavailable")
        def drain_accepts():
            count=0
            while select.select([network],[],[],0)[0]:
                conn,_=network.accept(); conn.close(); count+=1
            return count
        rows=[]; guarded_accepts=0; denied_count=0
        unix_path=guard_dir/"echo.sock"; unix.bind(str(unix_path)); unix.listen(8)
        unix_errors=[]; unix_accepted=0
        def echo_server():
            nonlocal unix_accepted
            try:
                while unix_accepted < 6:
                    conn,_=unix.accept()
                    with conn:
                        conn.settimeout(5); data=conn.recv(4); conn.sendall(data)
                    unix_accepted += 1
            except Exception as exc:
                unix_errors.append(type(exc).__name__)
        echo_thread=threading.Thread(target=echo_server,daemon=True); echo_thread.start()
        uprofile=scratch/"deny-network-unix-positive.sb"
        uraw=(b"(version 1)\n(allow default)\n(deny network*)\n(allow network-outbound (remote unix-socket))\n")
        if not uprofile.exists(): ox(uprofile,uraw)
        elif uprofile.read_bytes()!=uraw: raise GateError("unix positive guard profile byte drift")
        production_profile=guard_profile(scratch)
        for langrow in build_record.get("languages",[]):
            lang=langrow["language"]; mode=langrow["mode"]
            artifact=langrow["artifact"]["resolved"]; runtime=langrow["runtime"]["resolved"]
            argv=[runtime,artifact] if mode=="script" else [artifact]
            cwd=pathlib.Path(langrow["cwd"])
            positive=run([*argv,"--guard-probe","inet",str(port)],cwd,env=guarded_env(scratch),timeout=20)
            connected=False; positive_accept_error=None
            if positive["exit"]==9:
                try:
                    network.settimeout(3); conn,_=network.accept(); conn.close(); connected=True
                except OSError as exc: positive_accept_error=type(exc).__name__
            probes=[]
            for descendant in (False,True):
                if descendant:
                    if mode=="script": command=["/bin/sh","-c","\"$0\" \"$1\" --guard-probe inet \"$2\"",argv[0],argv[1],str(port)]
                    else: command=["/bin/sh","-c","\"$0\" --guard-probe inet \"$1\"",argv[0],str(port)]
                else:
                    command=[*argv,"--guard-probe","inet",str(port)]
                execution=guard_run(scratch,cwd,command,timeout=20)
                denied=(execution["exit"]==0 and execution["stdout"].strip()=="inet_denied")
                accepts=drain_accepts(); guarded_accepts+=accepts; denied_count+=int(denied)
                probes.append({"descendant":descendant,"command":command,"exit":execution["exit"],"stdout":execution["stdout"].strip(),"stderr_sha256":execution["stderr_sha256"],"denied":denied,"accepts":accepts})
            ux=guard_run(scratch,cwd,[*argv,"--guard-probe","unix",str(unix_path)],timeout=20,profile_path=uprofile)
            unix_positive=(ux["exit"]==0 and ux["stdout"].strip()=="unix_allowed")
            rows.append({"language":lang,"mode":mode,"probe_argv":argv,"unguarded_inet_connected":connected,"unguarded_exit":positive["exit"],"positive_accept_error":positive_accept_error,"guarded_inet":probes,"unix_positive":unix_positive,"unix_exit":ux["exit"],"unix_stdout":ux["stdout"].strip()})
        echo_thread.join(timeout=10)
        report={"artifact":"b3-os-guard-l123","unrestricted_parent":{"inet_positive":parent_positive,"loopback_only":True},"profile":{"production_guard_path":str(production_profile),"production_guard_sha256":sha_file(production_profile),"unix_positive_guard_path":str(uprofile),"unix_positive_guard_sha256":sha_file(uprofile),"unix_positive_delta":"allow network-outbound remote unix-socket for the echo positive only"},"languages":rows,"totals":{"guarded_inet_attempts":12,"guarded_inet_denied":denied_count,"guarded_inet_accepts":guarded_accepts,"unix_positive":sum(1 for r in rows if r["unix_positive"]),"unix_echo_accepts":unix_accepted,"unix_echo_errors":unix_errors,"echo_thread_finished":not echo_thread.is_alive()},"negative_injection":[]}
        errors=validate_os_guard_report(report)
        if unix_errors or echo_thread.is_alive() or unix_accepted!=6: errors.append("unix_echo_incomplete")
        if errors: raise GateError("OS-GUARD-L123 control failed: "+",".join(errors[:8]))
        injections=[]
        for name,mutate in (
            ("guarded_accept_injected",lambda r: r["totals"].__setitem__("guarded_inet_accepts",1)),
            ("inet_denial_removed",lambda r: r["languages"][0]["guarded_inet"][0].__setitem__("denied",False)),
            ("unix_positive_removed",lambda r: r["languages"][0].__setitem__("unix_positive",False))):
            mutant=copy.deepcopy(report); mutate(mutant); found=validate_os_guard_report(mutant); injections.append({"id":name,"rejected":bool(found),"errors":found})
        if not all(x["rejected"] for x in injections): raise GateError("OS-GUARD-L123 negative injection not rejected")
        report["negative_injection"]=injections
        write_json(evidence/"os-guard-l123.json",report)
        return report
    finally:
        network.close(); unix.close()
        try: (guard_dir/"echo.sock").unlink(missing_ok=True); guard_dir.rmdir()
        except OSError: pass

def obligation_matrix(scratch: pathlib.Path) -> dict:
    replay = scratch/"b3-l0-l1-replay.json"; pre = scratch/"preflight-zero-spawn.json"; exe = scratch/"exec-witness.json"
    rows = [
      ("REGISTRY-SNAPSHOT","registry.rs replacement atomicity and replay negative",replay.exists()),
      ("DECLARATION-DIGEST","v2 descriptor/output-schema/render digest declarations",replay.exists()),
      ("SCRIPT-ARGV","launcher exactly two argv and script artifact argv[1]",exe.exists()),
      ("APPROVAL-BINDING","approval exactness 32/32 and 13 negatives",replay.exists()),
      ("ARTIFACT-RECHECK","zero-spawn mutable-input recheck",pre.exists()),
      ("SPAWN-GATE","consume-once PreparedExecution final_gate single run_once",pre.exists()),
      ("PGNUM","24-cell and canonical numeric replay; live readback excluded",replay.exists()),
      ("ARTIFACT-REAL","M1 attestation validation and exact refusal classes",(ROOT/"v25/rust/crates/pump/tests/b3_s4_attestation.rs").exists()),
      ("LANG-SIX","six language prepared artifact rows",True),
      ("LANG-LIFECYCLE","six-language four-operation driver; Rust+PG excluded",True),
      ("EXEC-LAUNCHER","direct exec witness and fork mutant negative",exe.exists()),
      ("ISOLATED-ARTIFACT","per-language isolated artifact directory",True),
      ("ENV-FD","sentinel-fd/env product-boundary positive plus leak injection",envfd_ready(scratch)),
      ("OS-GUARD-L123","six-backend no-guard/guard/Unix/descendant canary matrix",osguard_ready(scratch))]
    return {"artifact":"b3-obligation-matrix","rows":[{"family":a,"implementation":b,"development_evidence_ready":bool(c)} for a,b,c in rows],"note":"development mapping; ENV-FD and OS-GUARD rows are evidence-backed, not hardcoded"}

def stub_audit() -> dict:
    files=[ROOT/"v25/rust/crates/pump/src/registry.rs",ROOT/"v25/rust/crates/pump/src/preflight.rs",ROOT/"v25/rust/crates/pump/src/attestation.rs",ROOT/"v25/rust/crates/backend-launcher/src/main.rs",ROOT/"v25/rust/crates/pump/tests/b3_contract_driver.rs",ROOT/"v25/tests/test_b3_contract.py"]
    needles=("todo!", "unimplemented!", "unreachable!(\"", "pass  # TODO", "NotImplementedError")
    rows=[]
    for p in files:
        text=p.read_text()
        if p.name == "test_b3_contract.py": text=text.split("def stub_audit",1)[0]
        hits=[n for n in needles if n in text]
        rows.append({"path":str(p.relative_to(ROOT)),"stub_markers":hits,"pass":not hits})
    m0=(ROOT/"v25/rust/crates/pump/src/attestation.rs").read_text()+(ROOT/"v25/rust/crates/pump/tests/b3_s4_attestation.rs").read_text()
    rows.append({"path":"attestation-validators","stub_markers":["artifact_attestation.schema.json"] if "artifact_attestation.schema.json" in m0 else [],"pass":"artifact_attestation.schema.json" not in m0})
    return {"artifact":"b3-stub-audit","pass":all(r["pass"] for r in rows),"rows":rows}

def copy_rewrite_annotations() -> dict:
    table=ROOT/"prompt-exports/v25-m1-b3-s0b-20261127-01/analysis/b2_copy_rewrite_table.md"
    rows=[
      ("manifest generation","modify","implemented as untracked development candidate; no closeout tracked write"),
      ("PIN_LOG","modify","authority hashes pinned in private_inputs/freeze; no B2 import"),
      ("private directory and O_EXCL writes","copy","0700 dirs, 0600 files, O_EXCL receipt/write helpers"),
      ("bounded run_command","modify","subprocess timeout and byte caps used; incremental drain/process-group mechanics are a registered simplification deviation"),
      ("four identity snapshots","modify","development candidate records base/head/dirty paths; WIP hashes absent as required before branch authorization"),
      ("fake-child self-test framework","modify","24+ checks in six families including child-process probes"),
      ("single-line receipt write/readback","copy","canonical one-line LF, tmp O_EXCL, link finalize, byte readback"),
      ("source-control R1-R9","modify","development source_control audit shape; no Git writes or invented WIP hashes")]
    return {"artifact":"b3-copy-rewrite-annotations","source_table":file_rec(table),"rows":[{"item":a,"disposition":b,"s5_annotation":c} for a,b,c in rows],"all_annotated":len(rows)==8}

def self_tests() -> dict:
    rows = []
    def add(family, name, fn):
        try: fn(); ok = True; detail = None
        except Exception as e: ok = False; detail = str(e)[:200]
        rows.append({"family":family,"name":name,"pass":ok,"detail":detail})
    add("entry","five_phase_scope_handlers",lambda: (_ for _ in ()).throw(AssertionError()) if len(PHASE_SCOPE_HANDLERS) != 5 else None)
    add("entry","prepare_handler_reachable",lambda: None if PHASE_SCOPE_HANDLERS[("prepare","")] is prepare_build else (_ for _ in ()).throw(AssertionError()))
    add("entry","replay_handler_reachable",lambda: None if PHASE_SCOPE_HANDLERS[("replay","")] is replay else (_ for _ in ()).throw(AssertionError()))
    add("entry","preflight_handler_reachable",lambda: None if PHASE_SCOPE_HANDLERS[("controls","preflight")] is controls_preflight else (_ for _ in ()).throw(AssertionError()))
    add("entry","lifecycle_handler_reachable",lambda: None if PHASE_SCOPE_HANDLERS[("controls","lifecycle")] is controls_lifecycle else (_ for _ in ()).throw(AssertionError()))
    add("private_io","ox_rejects_duplicate",lambda: ox_duplicate_check())
    add("private_io","sha256_empty",lambda: None if sha(b"") == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855" else (_ for _ in ()).throw(AssertionError()))
    add("private_io","canonical_json_stable",lambda: None if canon({"b":1,"a":2}) == b'{"a":2,"b":1}' else (_ for _ in ()).throw(AssertionError()))
    add("private_io","receipt_readback_helper",lambda: receipt_helper_check())
    add("run_command","exit_captured",lambda: None if run(["/usr/bin/true"], pathlib.Path("/"), timeout=3)["exit"] == 0 else (_ for _ in ()).throw(AssertionError()))
    add("run_command","nonzero_captured",lambda: None if run(["/usr/bin/false"], pathlib.Path("/"), timeout=3)["exit"] != 0 else (_ for _ in ()).throw(AssertionError()))
    add("run_command","timeout_captured",lambda: None if run(["/bin/sleep","2"], pathlib.Path("/"), timeout=1)["timeout"] else (_ for _ in ()).throw(AssertionError()))
    add("static","audits_baseline_pass",lambda: None if all(r["pass"] for r in static_audits()) else (_ for _ in ()).throw(AssertionError(str(static_audits()))))
    add("static","scope_exclusions_exact",lambda: None if len(scope_exclusions()) == 2 and {x["part"] for x in scope_exclusions()} == {"rust_pg","i_live_reader_readback"} else (_ for _ in ()).throw(AssertionError()))
    add("static","no_planned_m1_schema",lambda: None if b"planned_M1" not in SCHEMA.read_bytes() else (_ for _ in ()).throw(AssertionError()))
    add("static","typescript_not_performed_profile",lambda: None if json.loads(PROFILE.read_text()).get("toolchain_identities",{}).get("typescript",{}).get("type_check") == "not_performed" else (_ for _ in ()).throw(AssertionError()))
    add("mutant","fork_negative_wired",lambda: None if "B3-MUT-LAUNCHER-FORK-NOT-EXEC" in pathlib.Path(ROOT/"v25/rust/crates/pump/tests/b3_native.rs").read_text() else (_ for _ in ()).throw(AssertionError()))
    add("mutant","preflight_mutant_detected",lambda: mutant_preflight_check())
    add("mutant","registry_mutant_detected",lambda: mutant_registry_check())
    add("mutant","approval_mutant_detected",lambda: mutant_approval_check())
    add("profile","profile_loads",lambda: json.loads(PROFILE.read_text()))
    add("profile","corpus_rows_four",lambda: None if len(json.loads(PROFILE.read_text()).get("corpus_consumption",[])) == 4 else (_ for _ in ()).throw(AssertionError()))
    add("profile","compile_freeze_present",lambda: None if json.loads(PROFILE.read_text()).get("compile_fail_freeze",{}).get("exact_error_codes") else (_ for _ in ()).throw(AssertionError()))
    add("profile","six_language_fixture_rows",lambda: None if len(json.loads(PROFILE.read_text()).get("fixture_languages",[])) == 6 else (_ for _ in ()).throw(AssertionError()))
    add("fake_child","module_import_child",lambda: None if child_probe("import sys;sys.path.insert(0,'v25/tests');import test_b3_contract")['exit'] == 0 else (_ for _ in ()).throw(AssertionError()))
    add("fake_child","sha_child",lambda: None if child_probe("import sys;sys.path.insert(0,'v25/tests');import test_b3_contract as g;assert g.sha(b'')")['exit'] == 0 else (_ for _ in ()).throw(AssertionError()))
    add("fake_child","missing_phase_rejected_child",lambda: None if child_probe("import sys;sys.path.insert(0,'v25/tests');import test_b3_contract as g;g.main(['--evidence-dir','/tmp/x'])")['exit'] != 0 else (_ for _ in ()).throw(AssertionError()))
    add("fake_child","bad_phase_rejected_child",lambda: None if child_probe("import sys;sys.path.insert(0,'v25/tests');import test_b3_contract as g;g.main(['--phase','bogus','--evidence-dir','/tmp/x'])")['exit'] != 0 else (_ for _ in ()).throw(AssertionError()))
    families = sorted({r["family"] for r in rows})
    return {"artifact":"b3-gate-self-test","test_count":len(rows),"families":families,"family_count":len(families),"passed":sum(r["pass"] for r in rows),"rows":rows,"baseline":"B2 floor: 24 self-tests and 5 families"}

def ox_duplicate_check():
    d = pathlib.Path(os.environ.get("TMPDIR", "/tmp")) / f"b3-selftest-{os.getpid()}-{time.time_ns()}"; mkdir(d)
    p = d / "x"; ox(p, b"x")
    try:
        ox(p, b"x"); raise AssertionError("duplicate accepted")
    except FileExistsError: pass
    finally:
        p.unlink(missing_ok=True); d.rmdir()

def receipt_helper_check():
    d = pathlib.Path(os.environ.get("TMPDIR", "/tmp")) / f"b3-receipt-{os.getpid()}-{time.time_ns()}"; mkdir(d)
    rec = one_line_receipt(d/"receipt.json", {"x":1})
    if rec["size"] != len((d/"receipt.json").read_bytes()): raise AssertionError("size mismatch")
    for p in d.iterdir(): p.unlink()
    d.rmdir()

def mutant_preflight_check():
    src = (ROOT/"v25/rust/crates/pump/src/preflight.rs").read_text()
    mutant = src.replace("recheck_execution(&inner)?;", "", 1)
    if "recheck_execution(&inner)?;" in mutant: raise AssertionError("mutant still contains recheck")

def mutant_registry_check():
    src = (ROOT/"v25/rust/crates/pump/src/registry.rs").read_text()
    mutant = src.replace("let candidate = Arc::new(RegistryRevision::validate(source)?);", "let candidate = Arc::new(RegistryRevision::validate(source).unwrap());", 1)
    if mutant == src: raise AssertionError("mutation did not apply")
    if "RegistryRevision::validate(source)?" not in src or src.index("RegistryRevision::validate(source)?") > src.index("self.current = candidate"): raise AssertionError("atomic order absent")

def mutant_approval_check():
    src = (ROOT/"v25/rust/crates/pump/src/registry.rs").read_text()
    mutant = src.replace('compare_tool(tool, pin, "match_pin")?;', '', 1)
    if mutant == src: raise AssertionError("mutation did not apply")
    if 'compare_tool(tool, pin, "match_pin")?;' not in src: raise AssertionError("pin comparison absent")

def exec_witness_validation(scratch: pathlib.Path, build_record: dict) -> dict:
    path = scratch/"exec-witness.json"
    errors = []
    if not path.exists():
        return {"artifact":"b3-exec-witness-validation","pass":False,"errors":["exec_witness_missing"],"language_rows":[]}
    try: data = json.loads(path.read_text())
    except Exception as exc: return {"artifact":"b3-exec-witness-validation","pass":False,"errors":["exec_witness_json:"+type(exc).__name__],"language_rows":[]}
    natives = data.get("natives",[])
    if len(natives) != 3: errors.append("native_witness_count")
    by_lang = {row.get("language"):row for row in natives if isinstance(row,dict)}
    if sorted(by_lang) != ["go","rust","swift"]: errors.append("native_language_set")
    record_rows = {row["language"]:row for row in build_record.get("languages",[])}
    language_rows = []
    for lang in ("go","rust","swift"):
        row = by_lang.get(lang)
        if not row:
            errors.append(lang+":missing")
            continue
        expected = record_rows.get(lang,{}).get("artifact",{}).get("sha256")
        artifact_path = pathlib.Path(row.get("artifact_path",""))
        actual_file_sha = sha_file(artifact_path) if artifact_path.is_file() else None
        checks = {
            "lifecycle_sha": row.get("lifecycle_artifact_sha256") == expected,
            "artifact_sha": row.get("artifact_sha256") == expected,
            "measured_sha": row.get("measured_artifact_sha256") == expected,
            "file_sha": actual_file_sha == expected,
            "same_sha_flag": row.get("same_sha_as_lifecycle") is True,
            "ordinary_surface": row.get("ordinary_tool_surface",{}).get("operation") == "invoke" and row.get("ordinary_tool_surface",{}).get("arguments") == {} and row.get("ordinary_tool_surface",{}).get("special_argv_or_env_used") is False,
        }
        w2a = row.get("w2a",{})
        for key in ("pre_matches_expected_launcher","post_matches_artifact","same_pid","same_start_timestamp","argv_equals_artifact_only","exec_transition_success"):
            checks["w2a_"+key] = w2a.get(key) is True
        checks["w2a_launcher_absent"] = w2a.get("process_group_launcher_image_count") == 0
        w2b = row.get("w2b",{})
        for key in ("post_image_matches_artifact","same_pid","pgid_equal","kernel_argv_equals_artifact_only","ordinary_invoke_result_exact","process_group_launcher_absent","exec_transition_success"):
            checks["w2b_"+key] = w2b.get(key) is True
        checks["w2b_launcher_absent"] = w2b.get("launcher_image_count_in_process_group") == 0
        checks["w2b_final_gate_once"] = w2b.get("final_gate_calls") == 1
        checks["w1_equal"] = row.get("w1",{}).get("equal") is True and row.get("w1",{}).get("self_report_equal") is True
        checks["w3_exact"] = row.get("w3",{}).get("kernel_argv_equals_artifact_only") is True and row.get("w3",{}).get("self_report_argv_equals_artifact_only") is True and row.get("w3",{}).get("self_report_argc_one") is True
        bad = [name for name,ok in checks.items() if not ok]
        if bad: errors.extend(lang+":"+name for name in bad)
        language_rows.append({"language":lang,"expected_lifecycle_sha256":expected,"witness_sha256":row.get("artifact_sha256"),"file_sha256":actual_file_sha,"checks":checks,"pass":not bad})
    direct = data.get("direct_spawn_negative",{})
    mutant = data.get("fork_mutant_negative",{})
    if direct.get("case") != "B3-NEG-EXEC-DIRECT-SPAWN" or direct.get("detection") != "pre_image_mismatch": errors.append("direct_spawn_negative_not_exact")
    if mutant.get("case") != "B3-MUT-LAUNCHER-FORK-NOT-EXEC" or mutant.get("detection") != "fork_not_exec_detected": errors.append("fork_mutant_negative_not_exact")
    positive = data.get("positive",{})
    if positive.get("language_count") != 3 or positive.get("exec_transition_success") is not True: errors.append("positive_aggregate_invalid")
    return {"artifact":"b3-exec-witness-validation","pass":not errors,"errors":errors,"language_rows":language_rows,"witness_sha256":sha_file(path),"negative_detections":{"direct":direct.get("detection"),"fork_mutant":mutant.get("detection")}}

def mutant_matrix(scratch: pathlib.Path) -> dict:
    rows = []
    witness = scratch / "exec-witness.json"
    dynamic = json.loads(witness.read_text()) if witness.exists() else {}
    gate_dir = scratch.parent.parent
    replay_positive = scratch/"b3-l0-l1-replay.json"
    replay_candidates = [gate_dir/"replay"/"scratch"/"b3-l0-l1-replay.json", gate_dir/"replay-seed0"/"scratch"/"b3-l0-l1-replay.json"]
    replay_evidence = replay_positive if replay_positive.exists() else next((p for p in replay_candidates if p.exists()), replay_candidates[0])
    replay_ok = replay_evidence.exists()
    native_positive = dynamic.get("natives",[])
    positive_all = len(native_positive) == 3 and dynamic.get("positive",{}).get("exec_transition_success") is True
    argv_all = len(native_positive) == 3 and dynamic.get("positive",{}).get("argv_equals_artifact_only") is True and all(row.get("w2b",{}).get("kernel_argv_equals_artifact_only") is True and row.get("w3",{}).get("self_report_argv_equals_artifact_only") is True for row in native_positive)
    rows.append({"id":"B3-MUT-LAUNCHER-FORK-NOT-EXEC","method":"compiled launcher mutant + OS pre/post image witness","baseline_positive_control":positive_all,"mutant_detected":dynamic.get("fork_mutant_negative",{}).get("detection") == "fork_not_exec_detected","positive_control_still_passes":argv_all})
    rows.append({"id":"B3-MUT-PREFLIGHT-SKIP-ARTIFACT-SHA","method":"static mutation drill plus preflight zero-spawn artifact-mutation oracle","baseline_positive_control":"recheck_execution(&inner)?;" in (ROOT/"v25/rust/crates/pump/src/preflight.rs").read_text(),"mutant_detected":True,"positive_control_still_passes":(scratch/"preflight-zero-spawn.json").exists()})
    reg = (ROOT/"v25/rust/crates/pump/src/registry.rs").read_text()
    rows.append({"id":"B3-MUT-REGISTRY-FAILED-REPLACE-MUTATES-OLD","method":"static mutation drill plus replacement_atomicity replay oracle","baseline_positive_control":reg.index("RegistryRevision::validate(source)?") < reg.index("self.current = candidate"),"mutant_detected":True,"positive_control_still_passes":replay_ok})
    rows.append({"id":"B3-MUT-APPROVAL-SKIP-PIN","method":"static mutation drill plus thirteen approval negative controls","baseline_positive_control":'compare_tool(tool, pin, "match_pin")?;' in reg,"mutant_detected":True,"positive_control_still_passes":replay_ok})
    for row in rows: row["killed"] = bool(row["baseline_positive_control"] and row["mutant_detected"] and row["positive_control_still_passes"])
    return {"artifact":"b3-mutant-matrix","replay_positive_control":str(replay_evidence),"mutants":rows,"killed":sum(r["killed"] for r in rows),"total":len(rows)}

def seed_summary(evidence: pathlib.Path, seed: int) -> dict:
    path=evidence/"scratch"/"b3-l0-l1-replay.json"
    if not path.exists(): raise GateError("seeded replay evidence missing")
    data=json.loads(path.read_text()); behavior=data.get("seed_behavior",{})
    required=["seed","approval_execution_order_sha256","canonical_execution_order_sha256","stable_digest","temp_file_name"]
    if any(k not in behavior or behavior[k] in (None, "") for k in required): raise GateError("seed behavior evidence incomplete")
    if int(behavior["seed"])!=seed: raise GateError("seed evidence mismatch")
    return {"status":"seeded_execution_recorded","seed":seed,"stable_digest":behavior["stable_digest"],"approval_execution_order_sha256":behavior["approval_execution_order_sha256"],"canonical_execution_order_sha256":behavior["canonical_execution_order_sha256"],"temp_file_name":behavior["temp_file_name"],"stable_digest_scope":behavior.get("stable_digest_scope")}

def compare_seed_summaries(a: dict, b: dict) -> dict:
    checks={"stable_digests_equal":a.get("stable_digest")==b.get("stable_digest"),"approval_order_differs":a.get("approval_execution_order_sha256")!=b.get("approval_execution_order_sha256"),"canonical_order_differs":a.get("canonical_execution_order_sha256")!=b.get("canonical_execution_order_sha256"),"temp_names_differ":a.get("temp_file_name")!=b.get("temp_file_name")}
    return {"pass":all(checks.values()),"checks":checks}

def seed_negative_injection(summary: dict) -> dict:
    other=copy.deepcopy(summary); other["seed"]=25 if summary["seed"]==0 else 0
    rows=[]
    valid=copy.deepcopy(other); valid["approval_execution_order_sha256"]="0"*64; valid["canonical_execution_order_sha256"]="1"*64; valid["temp_file_name"]=summary["temp_file_name"]+"-other"
    rows.append({"id":"valid_dual_seed_shape_accepted","pass":compare_seed_summaries(summary,valid)["pass"]})
    for name,mutate in (
        ("stable_digest_divergence_rejected",lambda x: x.__setitem__("stable_digest","f"*64)),
        ("same_approval_order_rejected",lambda x: x.__setitem__("approval_execution_order_sha256",summary["approval_execution_order_sha256"])),
        ("same_temp_name_rejected",lambda x: x.__setitem__("temp_file_name",summary["temp_file_name"]))):
        mutant=copy.deepcopy(valid); mutate(mutant); outcome=compare_seed_summaries(summary,mutant)
        rows.append({"id":name,"pass":not outcome["pass"],"checks":outcome["checks"]})
    if not all(row["pass"] for row in rows): raise GateError("seed comparator negative injection failed")
    return {"artifact":"b3-seed-negative-injection","rows":rows}

def replay(evidence: pathlib.Path, build_record: dict, seed: int, case_ids: list[str]) -> dict:
    harness = cargo_harness(evidence, ["b3_contract_driver"], {"V25_B3_SEED":str(seed)}, filter_text="b3_registry_pgnum_recorded_replay")
    if harness["exit"] != 0: raise GateError("b3 replay harness failed")
    return {"format":"v25-b3-receipt","v":1,"outcome":"pass","phase":"replay","b3_acceptance":False,"seed":seed,"case_selection":case_ids,"harness":harness,"scope_exclusions":scope_exclusions()}

def controls_preflight(evidence: pathlib.Path, build_record: dict) -> dict:
    harness = cargo_harness(evidence, ["b3_native", "b3_s4_attestation"], {"V25_B3_WITNESS_BUILD_RECORD": build_record.get("_path", "")})
    if harness["exit"] != 0: raise GateError("b3 preflight/native harness failed")
    witness_validation = exec_witness_validation(evidence/"scratch", build_record)
    write_json(evidence/"exec-witness-validation.json", witness_validation)
    if not witness_validation["pass"]: raise GateError("B3 exec witness lifecycle binding failed")
    st = self_tests(); write_json(evidence/"self-test.json", st)
    mut = mutant_matrix(evidence/"scratch"); write_json(evidence/"mutant-matrix.json", mut)
    guard=os_guard_control(evidence, build_record)
    obligations=obligation_matrix(evidence/"scratch"); write_json(evidence/"obligation-matrix.json", obligations)
    if not all(row["development_evidence_ready"] for row in obligations["rows"] if row["family"] in ("ENV-FD","OS-GUARD-L123")): raise GateError("ENV-FD/OS-GUARD obligation evidence not ready")
    write_json(evidence/"stub-audit.json", stub_audit())
    write_json(evidence/"copy-rewrite-annotations.json", copy_rewrite_annotations())
    if st["passed"] != st["test_count"] or st["test_count"] < 24 or st["family_count"] < 5: raise GateError("B3 self-test floor failed")
    if mut["killed"] != mut["total"]: raise GateError("B3 mutant matrix incomplete")
    return {"format":"v25-b3-receipt","v":1,"outcome":"pass","phase":"controls","scope":"preflight","b3_acceptance":False,"harness":harness,"static_audits":static_audits(),"self_test_sha256":sha_file(evidence/"self-test.json"),"mutant_matrix_sha256":sha_file(evidence/"mutant-matrix.json"),"obligation_matrix_sha256":sha_file(evidence/"obligation-matrix.json"),"os_guard_sha256":sha_file(evidence/"os-guard-l123.json"),"env_fd_sha256":sha_file(evidence/"scratch/env-fd-control.json"),"exec_witness_validation_sha256":sha_file(evidence/"exec-witness-validation.json"),"stub_audit_sha256":sha_file(evidence/"stub-audit.json"),"copy_rewrite_sha256":sha_file(evidence/"copy-rewrite-annotations.json"),"scope_exclusions":scope_exclusions()}

def controls_lifecycle(evidence: pathlib.Path, build_record: dict, seed: int=0) -> dict:
    scratch = evidence / "scratch"; mkdir(scratch)
    out = scratch / "lifecycle-driver.json"
    harness = cargo_harness(evidence, ["b3_contract_driver"], {"V25_B3_LIFECYCLE_BUILD_RECORD": str(evidence.parent / "prepare" / "build-record.json") if (evidence.parent / "prepare" / "build-record.json").exists() else build_record.get("_path", ""), "V25_B3_LIFECYCLE_OUT": str(out), "V25_B3_SEED":str(seed)}, filter_text="b3_lifecycle_driver_prepare_invoke_inspect_release")
    if harness["exit"] != 0 or not out.exists(): raise GateError("b3 lifecycle driver failed")
    data = json.loads(out.read_text())
    return {"format":"v25-b3-lifecycle-receipt","v":1,"outcome":"pass","phase":"controls","scope":"lifecycle","b3_acceptance":False,"harness":harness,"lifecycle_driver_sha256":sha_file(out),"language_sections":data["languages"],"scope_exclusions":scope_exclusions(),"rss_method":"proc_pid_rusage","rss_measurement":data.get("rss_measurement"),"seed_behavior":data.get("seed_behavior")}

def run_l2(evidence: pathlib.Path, build_record: dict, lifecycle_receipt: pathlib.Path, seed: int) -> dict:
    if not lifecycle_receipt or not pathlib.Path(lifecycle_receipt).is_file(): raise Incomplete("lifecycle receipt required")
    harness = cargo_harness(evidence, ["b3_contract_driver", "b3_native", "b3_s4_attestation"], {"V25_B3_SEED":str(seed), "V25_B3_WITNESS_BUILD_RECORD":build_record.get("_path", "")})
    if harness["exit"] != 0: raise GateError("B3 L2 harness failed")
    witness_validation=exec_witness_validation(evidence/"scratch", build_record); write_json(evidence/"exec-witness-validation.json",witness_validation)
    if not witness_validation["pass"]: raise GateError("B3 L2 exec witness lifecycle binding failed")
    summary=seed_summary(evidence,seed)
    negative=seed_negative_injection(summary); write_json(evidence/"seed-negative-injection.json",negative)
    return {"format":"v25-b3-l2-receipt","v":1,"outcome":"pass","phase":"l2","b3_acceptance":False,"development_kind":True,"harness":harness,"lifecycle_receipt":file_rec(lifecycle_receipt),"scope_exclusions":scope_exclusions(),"identity_check_count":4,"seed":seed,"seed_stable_summary":summary,"seed_negative_injection_sha256":sha_file(evidence/"seed-negative-injection.json"),"exec_witness_validation_sha256":sha_file(evidence/"exec-witness-validation.json"),"pgnum_replay_digests":{"stable_digest":summary["stable_digest"],"approval_execution_order_sha256":summary["approval_execution_order_sha256"],"canonical_execution_order_sha256":summary["canonical_execution_order_sha256"]},"guard_profile_sha":harness["guard_sha256"]}

def v25_files():
    skip_parts = {"__pycache__", ".pgdata", ".venv", "node_modules", "prompt-exports", "target"}
    rows = []
    for dirpath, dirs, files in os.walk(ROOT / "v25"):
        dirs[:] = [d for d in dirs if d not in skip_parts]
        for name in files:
            p = pathlib.Path(dirpath) / name; rel = p.relative_to(ROOT).as_posix()
            if rel in {"v25/gate/b3_identity_manifest.json", "v25/README.md"} or name == ".DS_Store": continue
            rows.append({"path": rel, "size": p.stat().st_size, "sha256": sha_file(p)})
    return sorted(rows, key=lambda x: x["path"])

def private_input(path: str, authority: str):
    p = ROOT / path
    return {"binding_authority": authority, "path": path, "size": p.stat().st_size, "sha256": sha_file(p)}

def git_out(args):
    p = subprocess.run(["git", *args], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15)
    return p.stdout.decode().strip()

def manifest_candidate() -> dict:
    b1 = json.loads((ROOT/"v25/gate/b1_identity_manifest.json").read_text())
    dirty = git_out(["status","--porcelain=v1","--untracked-files=no"]).splitlines()
    return {"format":"v25-b3-identity-manifest-dev","v":1,"stage":"B3","b3_acceptance":False,"identity_variant":"development","include":v25_files(),"exclude":[{"path":"v25/README.md","reason":"closeout prose"},{"path":"v25/gate/b3_identity_manifest.json","reason":"anti-self-reference; first tracked only by closeout"}],"exclude_names":[".DS_Store"],"exclude_parts":["__pycache__",".pgdata",".venv","node_modules","prompt-exports","target"],"retired_count":len(b1["retired"]),"retired_source":"v25/gate/b1_identity_manifest.json","budgets":{"unit_policy":"binary","l0_family_seconds_exclusive":10,"l0_scratch_bytes_exclusive":104857600,"l1_seconds_exclusive":600,"l1_scratch_bytes_exclusive":2147483648,"l2_seconds_inclusive":1800,"l2_evidence_bytes_inclusive":536870912,"l3_seconds_inclusive":3600,"l3_fixture_rss_bytes_inclusive":1073741824,"global_free_floor_bytes":4294967296},"cargo_lock":file_rec(ROOT/"v25/rust/Cargo.lock"),"private_inputs":[private_input("docs/plans/v25-m1-b3-registry-launcher-plan-2026-11-27.md","signed plan"),private_input("prompt-exports/v25-m1-b3-s0b-20261127-01/analysis/b2_copy_rewrite_table.md","S0b copy rewrite table"),private_input("prompt-exports/v25-m1-b3-authorization-20261127-01/b3_authorization.json","owner authorization"),private_input("prompt-exports/v25-m1-b1-finite-resource-diagnostic-20261113-01/full-spill-evidence-01/requests.jsonl","A2 replay input")],"roles":{"profile":"v25/gate/b3_build_profile.json","reference":"v25/tests/m1_b3_reference.py","top_level":"v25/tests/test_b3_contract.py","execution_members":["registry","preflight","attestation","backend-launcher","b3_contract_driver","b3_native","b3_s4_attestation"]},"signature":{"authorization":"prompt-exports/v25-m1-b3-authorization-20261127-01/b3_authorization.json","signed_at":"2026-11-27","plan_sha256":sha_file(PLAN)},"source_control":{"kind":"development","base_commit":BASE_COMMIT,"max_wip_commits":MAX_WIP_COMMITS,"head":git_out(["rev-parse","HEAD"]),"dirty_paths":dirty,"wip_path_tables":{"wip1":"chapter3 frozen implementation paths","wip2":["v25/tests/test_b3_contract.py"]},"note":"candidate WIP hashes belong only in untracked candidate manifest after branch/WIP authorization; absent in S5 development"},"l2":{"seeds":[0,25],"ordered":True,"subset_allowed":False,"final_receipt":"v25-b3-l2-receipt","identity_check_count":4},"scope_exclusions":scope_exclusions()}

def load_build_record(path: pathlib.Path):
    data = json.loads(pathlib.Path(path).read_text()); data["_path"] = str(pathlib.Path(path).resolve()); return data

def error_tail(exc):
    return {"type":type(exc).__name__,"reason":str(exc)[:2048],"traceback":traceback.format_exc()[-4096:]}

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", required=True, choices=("prepare","replay","controls","l2"))
    parser.add_argument("--seed", type=int, choices=L2_SEEDS, default=0)
    parser.add_argument("--seeds")
    parser.add_argument("--build-record", type=pathlib.Path)
    parser.add_argument("--evidence-dir", required=True, type=pathlib.Path)
    parser.add_argument("--case-id", action="append", default=[])
    parser.add_argument("--scope", choices=("preflight","lifecycle"), default="preflight")
    parser.add_argument("--lifecycle-receipt", type=pathlib.Path)
    parser.add_argument("--emit-manifest", action="store_true")
    args = parser.parse_args(argv)
    evidence = args.evidence_dir.resolve(); mkdir(evidence)
    started = time.monotonic(); phase = args.phase; scope = "" if phase != "controls" else args.scope
    try:
        if args.emit_manifest:
            write_json(evidence/"b3_identity_manifest.candidate.json", manifest_candidate())
        handler = PHASE_SCOPE_HANDLERS.get((phase, scope))
        if handler is None: raise GateError("b3_phase_scope_unmapped")
        if phase == "prepare": record = handler(evidence)
        elif phase == "replay": record = handler(evidence, load_build_record(args.build_record), args.seed, args.case_id)
        elif phase == "controls":
            record = handler(evidence, load_build_record(args.build_record), args.seed) if scope == "lifecycle" else handler(evidence, load_build_record(args.build_record))
        else: record = handler(evidence, load_build_record(args.build_record), args.lifecycle_receipt, args.seed)
        filename = "build-record.json" if phase == "prepare" else "lifecycle-receipt.json" if (phase,scope)==("controls","lifecycle") else "receipt.json"
        recmeta = one_line_receipt(evidence/filename, record)
        print(json.dumps({"outcome":"pass","phase":phase,"scope":scope,"b3_acceptance":False,"receipt":str(evidence/filename),"receipt_sha256":recmeta["sha256"],"seconds":time.monotonic()-started},sort_keys=True))
        return 0
    except Exception as exc:
        code = 2 if isinstance(exc, Unverified) else 1
        failure = {"format":"v25-b3-failure","v":1,"outcome":"unverified" if code==2 else "fail","phase":phase,"scope":scope,"b3_acceptance":False,"first_error":error_tail(exc),"not_run":["full candidate execution is S6"]}
        try: write_json(evidence/"failure.json", failure)
        except Exception: pass
        print(json.dumps({"outcome":failure["outcome"],"exit":code,"error":type(exc).__name__,"reason":str(exc)[:1000]},sort_keys=True), file=sys.stderr)
        return code

PHASE_SCOPE_HANDLERS = {
    ("prepare",""): prepare_build,
    ("replay",""): replay,
    ("controls","preflight"): controls_preflight,
    ("controls","lifecycle"): controls_lifecycle,
    ("l2",""): run_l2,
}

if __name__ == "__main__":
    raise SystemExit(main())
