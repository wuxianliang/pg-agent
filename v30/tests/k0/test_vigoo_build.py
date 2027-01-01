#!/usr/bin/env python3
"""Build and inspect the pinned synchronous Blood guests without executing them."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = ROOT / "v30/contracts/manifest.toml"
MODES = ("direct", "review")
OWNED = ("schema", "compiler", "seed", "guest", "contract", "build", "tools", "policies", "resources", "provenance")
NEGATIVE_CODES = {
    "seed-pin-drift": "LOCK_INPUT_MISMATCH",
    "replacement-std": "STD_TREE_MISMATCH",
    "version-only-bridge": "BRIDGE_DIGEST_MISMATCH",
    "missing-opt-argv": "LOCK_INPUT_MISMATCH",
    "decoded-import": "COMPONENT_IMPORTS_NOT_EMPTY",
    "decoded-extra-export": "COMPONENT_EXPORT_SET_MISMATCH",
    "wrong-seed-archive": "SEED_ARCHIVE_MISMATCH",
    "wrong-seed-executable": "SEED_EXECUTABLE_MISMATCH",
    "repo-path-escape": "MANIFEST_INVALID",
    "missing-source-cli": "SOURCE_MATERIAL_MISSING",
}
PROFILE = {
    "target": "wasm32-wasip2", "package_target": "wasip2", "emit": ["component", "wit"],
    "emit_wit": True, "release": True, "opt": "z", "offline": True,
    "toolchain": "local", "jobs": 2, "threads": 2, "rounds": 2,
}


class GateError(Exception):
    def __init__(self, code, detail="", *, blocked=False):
        super().__init__(code, detail)
        self.code, self.detail, self.blocked = code, detail, blocked


def require(condition, code, detail="", *, blocked=False):
    if not condition:
        raise GateError(code, detail, blocked=blocked)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def packed(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")


def tree_index(root):
    require(root.is_dir() and not root.is_symlink(), "STD_TREE_MISMATCH")
    rows = {}
    for path in root.rglob("*"):
        mode = path.lstat().st_mode
        if not stat.S_ISDIR(mode):
            require(stat.S_ISREG(mode), "STD_TREE_MISMATCH")
            rows[path.relative_to(root).as_posix()] = sha(path)
    require(rows, "STD_TREE_MISMATCH", "empty-tree")
    return rows


def tree_digest(rows):
    # Same length-unambiguous path/hash stream as the independently pinned smoke kit.
    h = hashlib.sha256()
    for name in sorted(rows, key=PurePosixPath):
        h.update(name.encode("utf-8") + b"\0" + bytes.fromhex(rows[name]))
    return h.hexdigest()


def std_matches(path, expected):
    require(tree_digest(tree_index(path)) == expected, "STD_TREE_MISMATCH")


def read_toml(path, code):
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError):
        raise GateError(code) from None


def repo_file(rel, code):
    require(type(rel) is str and rel and "\\" not in rel and
            all(p not in {"", ".", ".."} for p in rel.split("/")), code)
    path = ROOT / rel
    require(path.resolve() == path and path.is_file(), code)
    return path


def validate_lock(lock):
    try:
        expected_hash = lock["integrity"]["inputs_sha256"]
        identity = {key: lock[key] for key in OWNED}
        compiler, seed, guest, build = (lock[k] for k in ("compiler", "seed", "guest", "build"))
        require(lock["schema"] == "v30-vigoo-build-lock-v1", "LOCK_SCHEMA_INVALID")
        require(all(re.fullmatch(r"[0-9a-f]{40}", compiler[key]) for key in ("commit", "std_commit")), "LOCK_SCHEMA_INVALID")
        pins = [expected_hash, compiler["bridge_sha256"], guest["std_tree_sha256"], seed["archive_sha256"],
                seed["executable_sha256"], lock["contract"]["wit_sha256"],
                *(lock["tools"][k] for k in ("wasm_tools_sha256", "clang_sha256", "wasm_ld_sha256")),
                *(lock["policies"][m]["sha256"] for m in MODES)]
        require(all(re.fullmatch(r"[0-9a-f]{64}", value) for value in pins), "LOCK_SCHEMA_INVALID")
        require(packed(build) == packed(PROFILE), "LOCK_INPUT_MISMATCH", "build-profile")
        require(guest["std_rule"] == "head_full_std" and guest["policy_modes"] == list(MODES) and guest["capabilities"] == [], "LOCK_INPUT_MISMATCH", "guest")
        require(lock["resources"] == {"min_free_bytes": 8 * 1024**3, "max_parallel_builds": 1, "command_timeout_seconds": 300}, "LOCK_INPUT_MISMATCH", "resources")
        require(digest(packed(identity)) == expected_hash, "LOCK_INPUT_MISMATCH", "input-digest")
    except (KeyError, TypeError, ValueError):
        raise GateError("LOCK_SCHEMA_INVALID") from None


def load_inputs(args):
    manifest = read_toml(MANIFEST, "MANIFEST_INVALID")
    try:
        wit_info = manifest["wit"]
        wit = repo_file(wit_info["path"], "MANIFEST_INVALID")
        lock_path = repo_file(manifest["build"]["lock_path"], "BUILD_LOCK_MISSING")
        export = f'{wit_info["package"]}/policy@{wit_info["version"]}'
        package_id = f'{wit_info["package"]}@{wit_info["version"]}'
    except (KeyError, TypeError):
        raise GateError("MANIFEST_INVALID") from None
    lock = read_toml(lock_path, "LOCK_SCHEMA_INVALID")
    validate_lock(lock)
    require(lock["contract"].get("manifest_path") == MANIFEST.relative_to(ROOT).as_posix(),
            "LOCK_INPUT_MISMATCH", "manifest-path")
    require(sha(wit) == wit_info["sha256"] == lock["contract"]["wit_sha256"], "WIT_CONTRACT_MISMATCH")
    default_kit = Path.home() / "Library/Caches/pg-agent/v30" / lock["compiler"]["commit"]
    kit = args.kit or Path(os.environ.get("V30_BLOOD_KIT", default_kit))
    kit = kit.resolve()
    bridge, std = kit / "bridge-blood", kit / "std"
    require(bridge.is_file() and not bridge.is_symlink() and os.access(bridge, os.X_OK) and std.is_dir(), "BLOOD_KIT_MISSING", blocked=True)
    check_fingerprint(bridge, lock["compiler"]["bridge_sha256"], "BRIDGE_DIGEST_MISMATCH")
    std_matches(std, lock["guest"]["std_tree_sha256"])
    tools = {}
    for exe, key in (("wasm-tools", "wasm_tools_sha256"), ("clang", "clang_sha256"), ("wasm-ld", "wasm_ld_sha256")):
        executable = shutil.which(exe)
        require(executable, "TOOL_MISSING", exe, blocked=True)
        # lld is a multicall binary: hashing follows the symlink, invoking it must
        # keep the wasm-ld basename so the driver selects WebAssembly linkage.
        path = Path(executable).absolute()
        check_fingerprint(path, lock["tools"][key], "TOOL_DIGEST_MISMATCH")
        tools[exe] = path
    policies = {}
    for mode in MODES:
        policy = lock["policies"][mode]
        path = repo_file(policy["path"], "POLICY_SOURCE_MISMATCH")
        check_fingerprint(path, policy["sha256"], "POLICY_SOURCE_MISMATCH")
        policies[mode] = path
    direct, review = (policies[m].read_bytes() for m in MODES)
    off, on = b"priv const REVIEW: bool = false", b"priv const REVIEW: bool = true"
    require(direct.count(off) == review.count(on) == 1 and direct.replace(off, on, 1) == review, "POLICY_MODE_MISMATCH")
    return lock, lock_path, wit, wit_info["version"], export, package_id, bridge, std, tools, policies


def check_fingerprint(path, expected, code):
    require(path.is_file() and sha(path) == expected, code)


def source_git(source, *argv, data=None):
    # Never fetch from a partial clone, run an alternate Git binary, or use object replacements.
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "GIT_NO_LAZY_FETCH": "1",
           "GIT_NO_REPLACE_OBJECTS": "1", "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": "",
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
    try:
        return subprocess.run(["/usr/bin/git", "-C", str(source), *argv], input=data,
                              env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=90, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        raise GateError("SOURCE_MATERIAL_UNAVAILABLE", blocked=True) from None


def git_object_index(source, commit, members):
    # ls-tree/cat-file read exact blobs without applying export-ignore or export-subst.
    source_git(source, "cat-file", "-e", f"{commit}^{{commit}}")
    listing = source_git(source, "ls-tree", "-r", "-z", commit, "--", *members)
    entries = []
    for row in listing.split(b"\0")[:-1]:
        meta, path = row.split(b"\t", 1)
        mode, kind, oid = meta.split(b" ")
        require(mode in {b"100644", b"100755"} and kind == b"blob", "SOURCE_TREE_MISMATCH")
        name = path.decode("utf-8")
        require(all(p not in {"", ".", ".."} for p in name.split("/")), "SOURCE_TREE_MISMATCH")
        entries.append((name, oid))
    require(entries and len(entries) == len({name for name, _ in entries}), "SOURCE_TREE_MISMATCH")
    require(all(any(name == member or name.startswith(member + "/") for name, _ in entries)
                for member in members), "SOURCE_TREE_MISMATCH", "missing-closure-member")
    contents = source_git(source, "cat-file", "--batch", data=b"".join(oid + b"\n" for _, oid in entries))
    offset = 0
    result = {}
    for name, oid in entries:
        end = contents.find(b"\n", offset)
        require(end != -1, "SOURCE_TREE_MISMATCH")
        header = contents[offset:end].split(b" ")
        require(len(header) == 3 and header[:2] == [oid, b"blob"] and header[2].isdigit(), "SOURCE_TREE_MISMATCH")
        start = end + 1
        end = start + int(header[2])
        require(contents[end:end + 1] == b"\n", "SOURCE_TREE_MISMATCH")
        result[name] = digest(contents[start:end])
        offset = end + 1
    require(offset == len(contents), "SOURCE_TREE_MISMATCH")
    return result


def verify_provenance(args, lock):
    observed, missing = {}, []
    compiler, seed = lock["compiler"], lock["seed"]
    if args.source:
        head_std = git_object_index(args.source, compiler["commit"], ["std"])
        require(all(name.startswith("std/") for name in head_std), "SOURCE_TREE_MISMATCH")
        head_std = {name.removeprefix("std/"): value for name, value in head_std.items()}
        require(tree_digest(head_std) == lock["guest"]["std_tree_sha256"], "SOURCE_TREE_MISMATCH", "head-std")
        observed["compiler_source_sha256"] = tree_digest(git_object_index(
            args.source, compiler["commit"], ["package.blood", *compiler["bootstrap_members"][1:]]))
        observed["compiler_pre_std_sha256"] = tree_digest(git_object_index(args.source, compiler["std_commit"], ["std"]))
    else:
        missing.append("source_clone_remeasurement")
    for path, key, code in (
        (args.seed_archive, "archive_sha256", "SEED_ARCHIVE_MISMATCH"),
        (args.seed, "executable_sha256", "SEED_EXECUTABLE_MISMATCH"),
    ):
        if path:
            check_fingerprint(path, seed[key], code)
            observed[f"seed_{key}"] = seed[key]
        else:
            missing.append(f"seed_{key}_remeasurement")
    return observed, missing


def run(argv, cwd, env, timeout, code):
    try:
        proc = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise GateError("COMMAND_TIMEOUT", code) from None
    if proc.returncode != 0:
        # cwd is an exclusive per-build directory. Keep diagnostics local.
        try:
            with (cwd / f"{code}.log").open("x", encoding="utf-8") as log:
                log.write(proc.stderr)
        except OSError:
            pass  # Diagnostics must not mask the typed gate failure.
        raise GateError(code, str(proc.returncode))
    return proc.stdout


def component_interface(decoded, package_id, expected_export):
    try:
        world, = decoded["worlds"]
        require(isinstance(world["imports"], dict) and isinstance(world["exports"], dict), "COMPONENT_DECODE_FAILED")
        require(not world["imports"], "COMPONENT_IMPORTS_NOT_EMPTY")
        require(len(world["exports"]) == 1, "COMPONENT_EXPORT_SET_MISMATCH")
        (item,) = world["exports"].values()
        ref = item.get("interface", {}).get("id")
        require(type(ref) is int and ref >= 0, "COMPONENT_EXPORT_SET_MISMATCH")
        interface = decoded["interfaces"][ref]
        owner = decoded["packages"][interface["package"]]
        package = owner["name"]
        namespace, separator, version = package.partition("@")
        require(separator and package == package_id and owner["interfaces"].get(interface["name"]) == ref,
                "COMPONENT_EXPORT_SET_MISMATCH")
        actual_export = f'{namespace}/{interface["name"]}@{version}'
        require(actual_export == expected_export, "COMPONENT_EXPORT_SET_MISMATCH")
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        raise GateError("COMPONENT_DECODE_FAILED") from None
    return {"imports": [], "exports": [actual_export]}


def build_argv(bridge, profile, entry, component, sidecar):
    return [str(bridge), "build", entry, "--release" if profile["release"] else "--dev",
            "--opt", profile["opt"], "--target", profile["target"], "--emit", profile["emit"][0],
            "--emit-wit", str(sidecar), "-o", str(component), "--offline"]


def verify_argv(argv, entry, component, sidecar):
    require(argv[1:] == ["build", entry, "--release", "--opt", "z", "--target", "wasm32-wasip2",
                        "--emit", "component", "--emit-wit", str(sidecar), "-o", str(component), "--offline"],
            "LOCK_INPUT_MISMATCH", "effective-argv")


def build_one(inputs, root, mode, round_no):
    lock, _, wit, version, export, package_id, bridge, std, tools, policies = inputs
    profile, guest = lock["build"], lock["guest"]
    work = root / f"round-{round_no}" / mode
    home, tmp, ws, out = (work / name for name in ("home", "tmp", "workspace", "out"))
    require(shutil.disk_usage(root).free >= lock["resources"]["min_free_bytes"], "RESOURCE_UNAVAILABLE", blocked=True)
    home.mkdir(parents=True); tmp.mkdir(); (ws / "app/wit").mkdir(parents=True); out.mkdir()
    shutil.copytree(std, ws / "std")
    std_matches(ws / "std", guest["std_tree_sha256"])
    shutil.copyfile(policies[mode], ws / "app/main.blood")
    shutil.copyfile(wit, ws / "app/wit/harness.wit")
    (ws / "workspace.blood").write_text('Workspace { members: ["std", "app"] }\n', encoding="utf-8")
    (ws / "app/package.blood").write_text(
        'Package { name: %s, version: %s, caps: [], wit: [Wit { path: "wit", world: %s, ns: %s, target: %s }] }\n'
        % tuple(json.dumps(x) for x in (guest["package_name"], version, guest["world"], guest["wit_namespace"], profile["package_target"])),
        encoding="utf-8",
    )
    require(not any(home.iterdir()), "WORKSPACE_NOT_ISOLATED")
    require(sha(ws / "app/main.blood") == lock["policies"][mode]["sha256"] and
            sha(ws / "app/wit/harness.wit") == lock["contract"]["wit_sha256"], "SOURCE_MUTATED")
    env = {"HOME": str(home), "TMPDIR": str(tmp), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
           "BLOOD_OFFLINE": "1", "BLOOD_TOOLCHAIN": profile["toolchain"], "BLOOD_JOBS": str(profile["jobs"]),
           "BLOOD_THREADS": str(profile["threads"]), "BLOOD_CC": str(tools["clang"]),
           "BLOOD_WASM_LD": str(tools["wasm-ld"]), "LC_ALL": "C", "LANG": "C", "TZ": "UTC"}
    timeout = lock["resources"]["command_timeout_seconds"]
    entry = guest["package_name"]
    run([str(bridge), "check", entry, "--offline"], ws, env, timeout, "BLOOD_CHECK_FAILED")
    run([str(bridge), "lint", entry], ws, env, timeout, "BLOOD_LINT_FAILED")
    component, sidecar = out / "policy.wasm", out / "policy.wit"
    command = build_argv(bridge, profile, entry, component, sidecar)
    verify_argv(command, entry, component, sidecar)
    run(command, ws, env, timeout, "BLOOD_BUILD_FAILED")
    require(all(p.is_file() and not p.is_symlink() and p.stat().st_size > 0 for p in (component, sidecar)), "BUILD_OUTPUT_MISSING")
    wt = str(tools["wasm-tools"])
    run([wt, "validate", str(component)], ws, env, timeout, "COMPONENT_VALIDATE_FAILED")

    def normalized(path):
        return run([wt, "component", "wit", "--no-docs", str(path)], ws, env, timeout, "WIT_NORMALIZATION_FAILED").strip()

    normalized_wit = normalized(wit)
    require(normalized_wit == normalized(sidecar), "EMITTED_WIT_MISMATCH", mode)
    decoded = json.loads(run([wt, "component", "wit", "--json", str(component)], ws, env, timeout, "COMPONENT_DECODE_FAILED"))
    interface = component_interface(decoded, package_id, export)
    run([wt, "component", "targets", str(wit), "--world", guest["world"], str(component)],
        ws, env, timeout, "COMPONENT_TARGET_MISMATCH")
    return {"mode": mode, "round": round_no, "build_dir": f"round-{round_no}/{mode}",
            "home_initially_empty": True, "check": 0, "lint": 0, "build": 0, "validate": 0, "targets": 0,
            "component_sha256": sha(component), "component_bytes": component.stat().st_size,
            "sidecar_sha256": sha(sidecar), "normalized_wit_sha256": digest(normalized_wit.encode()),
            "interface": interface}


def negative_controls(inputs, root):
    lock, _, _, _, export, package_id, bridge, _, tools, _ = inputs
    seen = {}

    def rejects(name, action):
        try:
            action()
        except GateError as exc:
            require(exc.code == NEGATIVE_CODES[name], "NEGATIVE_EXPECTATION_MISSED", name)
            seen[name] = exc.code
        else:
            raise GateError("NEGATIVE_EXPECTATION_MISSED", name)

    changed = copy.deepcopy(lock)
    changed["seed"]["archive_sha256"] = "0" * 64
    rejects("seed-pin-drift", lambda: validate_lock(changed))
    substitute = root / "substitute"
    substitute.mkdir()
    (substitute / "std.blood").write_bytes(b"synthetic wrong std\n")
    rejects("replacement-std", lambda: std_matches(substitute, lock["guest"]["std_tree_sha256"]))
    wrong_bridge = root / "wrong-bridge"
    wrong_bridge.write_bytes(b"#!/bin/sh\nprintf '%s\\n' 'blood 0.0.26 (store vintage #33f2e756)'\n")
    rejects("version-only-bridge", lambda: check_fingerprint(wrong_bridge, lock["compiler"]["bridge_sha256"], "BRIDGE_DIGEST_MISMATCH"))
    entry = lock["guest"]["package_name"]
    component, sidecar = root / "out.wasm", root / "out.wit"
    argv = build_argv(bridge, lock["build"], entry, component, sidecar)
    opt = argv.index("--opt")
    rejects("missing-opt-argv", lambda: verify_argv(argv[:opt] + argv[opt + 2:], entry, component, sidecar))

    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "HOME": str(root)}
    for name, wat in {
        "decoded-import": '(component (import "unexpected" (func)))',
        "decoded-extra-export": '(component (component $empty) (instance $reply (instantiate $empty)) '
                                '(export "extra" (instance $reply)) (export "another" (instance $reply)))',
    }.items():
        path = root / f"{name}.wat"
        path.write_text(wat + "\n", encoding="utf-8")
        binary = path.with_suffix(".wasm")
        tool = str(tools["wasm-tools"])
        run([tool, "parse", str(path), "-o", str(binary)], root, env, 30, "NEGATIVE_FIXTURE_INVALID")
        run([tool, "validate", str(binary)], root, env, 30, "NEGATIVE_FIXTURE_INVALID")
        decoded = json.loads(run([tool, "component", "wit", "--json", str(binary)], root, env,
                                 30, "NEGATIVE_FIXTURE_INVALID"))
        rejects(name, lambda: component_interface(decoded, package_id, export))

    # Exercise the same provenance checks with deliberately wrong material, never execute it.
    wrong_seed = argparse.Namespace(source=None, seed_archive=wrong_bridge, seed=None)
    rejects("wrong-seed-archive", lambda: verify_provenance(wrong_seed, lock))
    wrong_seed.seed_archive, wrong_seed.seed = None, wrong_bridge
    rejects("wrong-seed-executable", lambda: verify_provenance(wrong_seed, lock))
    rejects("repo-path-escape", lambda: repo_file("v30/contracts/../tests/outside", "MANIFEST_INVALID"))

    # Re-enter the public CLI without source or seed variables; it must exit before creating its run root.
    # The resulting absence of scratch output also prevents recursion into this matrix.
    isolated_output = root / "missing-source-cli"
    isolated_output.mkdir()
    env["PATH"] = os.pathsep.join([*(str(path.parent) for path in tools.values()), "/usr/bin", "/bin"])
    proc = subprocess.run([sys.executable, "-IB", str(Path(__file__).resolve()), "--kit", str(bridge.parent),
                           "--output-parent", str(isolated_output)], cwd=root, env=env,
                          capture_output=True, text=True, timeout=40)
    absence = json.loads(proc.stdout)
    require(proc.returncode == 2 and absence.get("status") == "blocked" and absence.get("rounds") == []
            and "source_clone_remeasurement" in absence.get("blocked", [])
            and not any(isolated_output.iterdir()), "NEGATIVE_EXPECTATION_MISSED", "missing-source-cli")
    seen["missing-source-cli"] = absence.get("failure_code")
    require(seen == NEGATIVE_CODES, "NEGATIVE_EXPECTATION_MISSED", "matrix-coverage")
    return seen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path)
    for flag, key in (("source", "V30_BLOOD_SOURCE"), ("seed", "V30_BLOOD_SEED"), ("seed-archive", "V30_BLOOD_SEED_ARCHIVE")):
        parser.add_argument(f"--{flag}", type=Path, default=os.environ.get(key))
    parser.add_argument("--diagnostic-kit-only", action="store_true", help="Build from pinned kit, but never return formal success")
    parser.add_argument("--output-parent", type=Path, help="Existing private directory for a fresh retained run")
    args = parser.parse_args()
    report = {"schema": "v30-k0-2-vigoo-build-report-v1", "rounds": [],
              "not_run": ["self_bootstrap_fixed_point", "compiler_rebuild", "full_extension_distribution", "k0_4_runtime", "k0_7_rebuild"]}
    try:
        inputs = load_inputs(args)
        lock, lock_path, wit, _, _, _, bridge, std, tools, policies = inputs
        snapshot_paths = [MANIFEST, lock_path, wit, bridge, *tools.values(), *policies.values()]
        before = {p: sha(p) for p in snapshot_paths}
        report.update({"compiler_commit": lock["compiler"]["commit"], "bridge_sha256": before[bridge],
                       "lock_sha256": before[lock_path], "manifest_sha256": before[MANIFEST], "wit_sha256": before[wit],
                       "build_gate_sha256": sha(Path(__file__)), "std_tree_sha256": lock["guest"]["std_tree_sha256"],
                       "tools": {k: before[p] for k, p in tools.items()},
                       "sources": {m: before[p] for m, p in policies.items()}})
        provenance, missing = verify_provenance(args, lock)
        report["provenance"] = provenance
        report["blocked"] = missing
        require(not missing or args.diagnostic_kit_only, "SOURCE_MATERIAL_MISSING", blocked=True)
        parent = (args.output_parent or Path(tempfile.gettempdir())).resolve(strict=True)
        require(parent.is_dir() and (not parent.is_relative_to(ROOT) or parent.is_relative_to(ROOT / "prompt-exports")), "OUTPUT_DIRECTORY_INVALID")
        require(shutil.disk_usage(parent).free >= lock["resources"]["min_free_bytes"], "RESOURCE_UNAVAILABLE", blocked=True)
        root = Path(tempfile.mkdtemp(prefix="v30-k02-", dir=parent))
        # The locator is private stderr; stdout is the reproducible, shareable record.
        print(f"Private build directory: {root}", file=sys.stderr, flush=True)
        negative_dir = root / "negatives"
        negative_dir.mkdir()
        report["negatives"] = negative_controls(inputs, negative_dir)
        for round_no in (1, 2):
            for mode in MODES:
                report["rounds"].append(build_one(inputs, root, mode, round_no))
        for mode in MODES:
            a, b = (r for r in report["rounds"] if r["mode"] == mode)
            require(a == {**b, "round": a["round"], "build_dir": a["build_dir"]}, "NONDETERMINISTIC_BUILD", mode)
            for artifact in ("policy.wasm", "policy.wit"):
                require((root / a["build_dir"] / "out" / artifact).read_bytes() ==
                        (root / b["build_dir"] / "out" / artifact).read_bytes(), "NONDETERMINISTIC_BUILD", mode)
        require(report["rounds"][0]["component_sha256"] != report["rounds"][1]["component_sha256"], "POLICY_ARTIFACTS_IDENTICAL")
        require(all(sha(p) == value for p, value in before.items()), "SOURCE_MUTATED")
        std_matches(std, lock["guest"]["std_tree_sha256"])
        require(not args.diagnostic_kit_only, "KIT_DIAGNOSTIC_ONLY", blocked=True)
        stage = root / "publication-staging"
        stage.mkdir()
        for record in report["rounds"][:2]:
            dest = stage / f'{record["mode"]}.wasm'
            shutil.copyfile(root / record["build_dir"] / "out/policy.wasm", dest)
            require(sha(dest) == record["component_sha256"], "PUBLICATION_FAILED")
        report.update(status="pass", exit_code=0)
        with (stage / "build.json").open("xb") as stream:
            stream.write(packed(report) + b"\n")
        stage.rename(root / "delivery")
    except GateError as exc:
        report.update(status="blocked" if exc.blocked else "fail", exit_code=2 if exc.blocked else 1,
                      failure_code=exc.code, failure_detail=exc.detail)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        report.update(status="fail", exit_code=3, failure_code="INTERNAL_ERROR", failure_detail=type(exc).__name__)
    print(packed(report).decode("utf-8"))
    return report["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
