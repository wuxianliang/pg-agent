#!/usr/bin/env python3
"""Offline K0.5 gate. Python builds and checks receipts; native code owns PG/libpq."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = ROOT / "v30/contracts/manifest.toml"
SQL = ROOT / "v30/pg/roles/k0_bootstrap.sql"
SOURCE = ROOT / "v30/pg/bootstrap/bootstrap.c"
PG_PIN = "9df8a3775c717dcd8526f0b7b78f911271aff6d2"
TMP = Path("/private/tmp")
REQUIRED = {"bin/initdb", "bin/pg_config", "bin/pg_ctl", "bin/postgres", "include/libpq-fe.h",
            "lib/libpq.5.dylib", "share/pgembed/build-metadata.json", "share/postgresql/postgres.bki",
            "share/postgresql/pg_hba.conf.sample", "share/postgresql/pg_ident.conf.sample",
            "share/postgresql/postgresql.conf.sample"}
NEGATIVES = {"wrong-major": "PGDATA_MAJOR_MISMATCH", "existing-data": "PGDATA_NOT_NEW",
             "old-postmaster-marker": "POSTMASTER_EXISTS", "wrong-contract": "MANIFEST_DIGEST_MISMATCH",
             "wrong-artifact": "ARTIFACT_DIGEST_MISMATCH", "shared-socket-link": "SOCKET_PATH_UNSAFE",
             "wrong-socket-mode": "SOCKET_PERMISSION_INVALID", "tcp-input": "TCP_FORBIDDEN"}


class GateError(Exception):
    pass


def require(value, code):
    if not value:
        raise GateError(code)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def run(argv, env, timeout=12):
    return subprocess.run(argv, env=env, capture_output=True, text=True, timeout=timeout)


def dev_env(home):
    return {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LC_ALL": "C", "HOME": str(home),
            "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "", "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null"}


def safe_file(base, rel):
    require(type(rel) is str and re.fullmatch(r"[A-Za-z0-9_./-]+", rel) and
            all(x not in {"", ".", ".."} for x in rel.split("/")), "CONTRACT_PATH_UNSAFE")
    p = base / rel
    require(p.is_file() and p.resolve() == p, "ARTIFACT_PATH_UNSAFE")
    return p


def inputs(source, bundle):
    ref = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))["extensions"]["k0_5_pg"]
    require(ref == {"schema": "v30-k0-5-pg-ref-v1", "path": "v30/contracts/pg/distribution.json",
                    "sha256": ref.get("sha256")} and re.fullmatch(r"[0-9a-f]{64}", ref["sha256"]), "MANIFEST_INVALID")
    contract = safe_file(ROOT, ref["path"])
    require(sha(contract) == ref["sha256"], "MANIFEST_DIGEST_MISMATCH")
    lock = json.loads(contract.read_bytes())
    require(lock["schema"] == "v30-k0-5-pg-distribution-v1" and lock["source"]["pgembed_commit"] == PG_PIN,
            "CONTRACT_INVALID")
    require(lock["postgres"] == {"major": 18, "version": "18.4", "version_num": 180004}, "CONTRACT_VERSION_MISMATCH")
    require(lock["extensions"] == [{"name": "pgagent_blood", "kind": "trusted-native", "required_for": "runtime",
                                   "binding_state": "unbound", "expected_version": None}], "EXTENSION_POLICY_INVALID")
    require(sys.platform == "darwin" and os.uname().machine == "arm64" and os.getuid() != 0 and
            os.getuid() == os.geteuid(), "PLATFORM_NOT_ADMITTED")
    require(bundle == source / "src/pgembed/pginstall", "DISTRIBUTION_NOT_SAME_TREE")
    git = ["/usr/bin/git", "-C", str(source)]
    head = run([*git, "rev-parse", "HEAD"], dev_env(TMP))
    require(head.returncode == 0 and head.stdout.strip() == PG_PIN, "SOURCE_REVISION_MISMATCH")
    clean = run([*git, "status", "--porcelain", "--", "pgbuild/Makefile", "src/pgembed/postgres_server.py"], dev_env(TMP))
    require(clean.returncode == 0 and clean.stdout == "", "SOURCE_DRIFT")
    require(set(lock["artifacts"]) == REQUIRED, "ARTIFACT_SET_MISMATCH")
    for rel, want in lock["artifacts"].items():
        require(re.fullmatch(r"[0-9a-f]{64}", want) and sha(safe_file(bundle, rel)) == want,
                "ARTIFACT_DIGEST_MISMATCH")
    metadata = json.loads((bundle / "share/pgembed/build-metadata.json").read_bytes())["postgres"]
    require(metadata["version"] == lock["postgres"]["version"] and metadata["major"] == lock["postgres"]["major"] and
            metadata["source_commit"] == lock["source"]["postgres_commit"], "BUNDLE_METADATA_MISMATCH")
    for tool in ("postgres", "pg_config", "initdb", "pg_ctl"):
        got = run([str(bundle / "bin" / tool), "--version"], dev_env(TMP))
        require(got.returncode == 0 and re.search(r"(?:^|\s)18\.4$", got.stdout.strip()), "PG_VERSION_MISMATCH")
    return contract, ref["sha256"], lock


def build(home, bundle, pin, *, test):
    contract, contract_sha, lock = pin
    out = home / ("test" if test else "normal")
    out.mkdir(mode=0o700)
    declared = ["struct k05_artifact { const char *path, *sha; };",
                "static const struct k05_artifact k05_artifacts[] = {"]
    for rel, value in sorted(lock["artifacts"].items()):
        declared.append(f"  {{{json.dumps(rel)}, {json.dumps(value)}}},")
    declared += ["};", f"static const int k05_major = {lock['postgres']['major']};",
                 f"static const int k05_version = {lock['postgres']['version_num']};",
                 f"static const char k05_manifest_sha[] = {json.dumps(contract_sha)};",
                 f"static const char k05_repository[] = {json.dumps(str(ROOT))};",
                 f"static const char k05_required_extension[] = {json.dumps(lock['extensions'][0]['name'])};",
                 f"static const char k05_binding_state[] = {json.dumps(lock['extensions'][0]['binding_state'])};",
                 f"static const char k05_roles[] = {json.dumps(SQL.read_text(encoding='utf-8'))};"]
    (out / "k05_pins.h").write_text("\n".join(declared)+"\n", encoding="utf-8")
    binary = out / "pg-boot"
    result = run(["/usr/bin/clang", "-std=c17", "-Wall", "-Wextra", "-Werror", "-Wno-deprecated-declarations",
                  *( ["-DK05_TEST=1"] if test else []), "-I", str(out), "-I", str(bundle / "include"),
                  str(SOURCE), "-o", str(binary)], dev_env(home), 90)
    (out / "compiler.stderr").write_text(result.stderr, encoding="utf-8")
    require(result.returncode == 0, "NATIVE_BUILD_FAILED")
    return binary


def invoke(binary, bundle, contract, scratch, *extra):
    home = scratch.parent if isinstance(scratch, Path) else TMP
    result = run([str(binary), str(bundle), str(contract), str(scratch), *extra], dev_env(home), 130)
    try:
        report = json.loads(result.stdout)
        require(isinstance(report, dict), "REPORT_INVALID")
    except (ValueError, GateError):
        raise GateError("NATIVE_RESPONSE_INVALID") from None
    if isinstance(scratch, Path) and scratch.is_dir():
        with (scratch / "result.json").open("x", encoding="utf-8") as output:
            output.write(json.dumps(report, sort_keys=True)+"\n")
    return result.returncode, report


def negative_cases(root, binary, bundle, contract):
    results = {}

    def reject(name, setup=None, *, b=bundle, c=contract, tcp=False):
        d = root / name
        d.mkdir(mode=0o700)
        if setup:
            setup(d)
        rc, report = invoke(binary,b,c,"127.0.0.1" if tcp else d)
        code = report["reason"]
        require(rc == 1 and code == NEGATIVES[name] and report["runtime_admission"] == "NOT_EVALUATED"
                and report["runtime_probe"] == "not_run" and report["diagnostic"] == "UNAVAILABLE"
                and not (d / "postgres.log").exists(),
                f"NEGATIVE_MISSED:{name}:{code}")
        results[name] = code

    def wrong_major(d):
        (d / "data").mkdir(mode=0o700)
        (d / "data/PG_VERSION").write_bytes(b"17\n")

    def old_pid(d):
        (d / "data").mkdir(mode=0o700)
        (d / "data/postmaster.pid").write_bytes(b"1\n")

    wrong_c = root / "tampered.json"
    wrong_c.write_bytes(contract.read_bytes() + b"\n")
    wrong_b = root / "phony-package"
    (wrong_b / "bin").mkdir(parents=True)
    (wrong_b / "bin/initdb").write_bytes(b"not the verified initdb\n")
    reject("wrong-major", wrong_major)
    reject("existing-data", lambda d: (d / "data").mkdir(mode=0o700))
    reject("old-postmaster-marker", old_pid)
    require((root / "old-postmaster-marker/data/postmaster.pid").read_bytes() == b"1\n", "FOREIGN_PID_TOUCHED")
    reject("wrong-contract", c=wrong_c)
    reject("wrong-artifact", b=wrong_b)
    reject("shared-socket-link", lambda d: (d / "sock").symlink_to(TMP, target_is_directory=True))

    def wrong_mode(d):
        p = d / "sock"
        p.mkdir()
        p.chmod(0o777)

    reject("wrong-socket-mode", wrong_mode)
    reject("tcp-input", tcp=True)
    require(results == NEGATIVES, "INCOMPLETE_NEGATIVE_MATRIX")
    return results


def private_scratch_parent(path):
    if path is None:
        return TMP
    require(path.is_absolute() and path.resolve()==path and path.is_relative_to(TMP) and path!=TMP,
            "SCRATCH_PARENT_INVALID")
    state=path.stat()
    require(stat.S_ISDIR(state.st_mode) and stat.S_IMODE(state.st_mode)==0o700 and state.st_uid==os.geteuid(),
            "SCRATCH_PARENT_INVALID")
    # Darwin sockaddr_un has 104 pathname bytes, including space for the lock suffix.
    require(len(os.fsencode(path / "pg30-k05-XXXXXXXX/sock/.s.PGSQL.55484.lock")) < 104,
            "SCRATCH_PARENT_TOO_LONG")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pgembed-source", required=True, type=Path)
    parser.add_argument("--distribution-root", required=True, type=Path)
    parser.add_argument("--preflight", action="store_true", help="Build and run pre-start refusal checks only")
    parser.add_argument("--scratch-parent", type=Path, help="Existing owner-only short Unix root under /private/tmp")
    args = parser.parse_args()
    out = {"schema": "v30-k0-5-pg-gate-v1", "status": "fail", "rounds": [],
           "not_run": ["pgagent_blood_install_and_execution", "product_runtime", "crash_recovery", "forced_stop",
                       "relocated_distribution", "real_provider", "k0_7_rebuild"]}
    try:
        os.umask(0o077)
        source, bundle = args.pgembed_source.resolve(strict=True), args.distribution_root.resolve(strict=True)
        pin = inputs(source,bundle)
        parent = private_scratch_parent(args.scratch_parent)
        require(shutil.disk_usage(parent).free >= 12*1024**3, "DISK_RESERVE_LOW")
        scratch = Path(tempfile.mkdtemp(prefix="pg30-k05-", dir=parent))
        print(f"Private retained evidence: {scratch}", file=sys.stderr, flush=True)
        normal, test = build(scratch,bundle,pin,test=False), build(scratch,bundle,pin,test=True)
        out.update(contract_sha256=pin[1], bootstrap_source_sha256=sha(SOURCE),
                   roles_sha256=sha(SQL), libpq_sha256=pin[2]["artifacts"]["lib/libpq.5.dylib"])
        out["negative_prestart"] = negative_cases(scratch,normal,bundle,pin[0])
        if args.preflight:
            out["status"] = "preflight_only"
        else:
            for index in (1,2):
                d=scratch/f"round-{index}"
                d.mkdir(mode=0o700)
                selected = normal if index == 1 else test
                rc, r = invoke(selected,bundle,pin[0],d,*( ["--test-trust"] if index==2 else []))
                # Wrong-password errors during the connection handshake don't have PGresult.
                # Require the server SQLSTATE on the owned instance, expose only its code.
                log = (d / "postgres.log").read_bytes()
                wrong = re.search(rb'(?m)^28P01 [^\n]*password authentication failed for user "k0_diag"\s*$', log)
                require(wrong and not any(marker in log for marker in (b'SCRAM-SHA-256$', b'ALTER ROLE')),
                        "AUTH_SQLSTATE_OR_LOG_BOUNDARY")
                out["rounds"].append({"round":index,"socket_label":"sock/.s.PGSQL.55484",
                                      "wrong_password_sqlstate":"28P01",**r})
                require(rc==0 and r["bootstrap"]=="PASS" and r["diagnostic"]=="READY" and
                        r["runtime_admission"]=="DENIED" and r["runtime_probe"]=="not_run" and
                        r["reason"]=="EXTENSION_MISSING" and r["binding_state_declared"]=="unbound" and
                        r["cleanup"]=="CLEAN" and r["pg_version_num"]==r["libpq_version_num"]==180004 and
                        r["transport"]=="unix" and r["os_listener_unix_only"] and r["idle_reuse"] and r["install_login_closed"] and
                        r["wrong_password_rejected"] and r["no_password_rejected"] and
                        r["diagnostic_ddl_rejected"] and r["trust_control"]==("rejected" if index==2 else "not_run"),
                        f"ROUND_FAILED:{index}:{r['reason']}")
                require(not (d/"data/postmaster.pid").exists() and not (d/"sock/.s.PGSQL.55484").exists(), "CLEANUP_NOT_PROVED")
            out["status"] = "pass"
    except (GateError, OSError, KeyError, TypeError, ValueError, subprocess.TimeoutExpired) as exc:
        out["failure"] = str(exc) if isinstance(exc,GateError) else type(exc).__name__
    print(json.dumps(out,sort_keys=True))
    return 0 if out["status"] == "pass" or (args.preflight and out["status"] == "preflight_only") else 2


if __name__ == "__main__":
    raise SystemExit(main())
