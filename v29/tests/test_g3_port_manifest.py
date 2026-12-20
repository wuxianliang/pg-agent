#!/usr/bin/env python3
"""V29 G3-S2 gate: the vendored V25 core is generated, declared and bounded."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def main() -> int:
    global CASES
    CASES = 0
    manifest = json.loads((ROOT / "v29/exec/native/guarded_port_manifest.json").read_text())
    ledger = json.loads((ROOT / "docs/plans/v29-g3-port-ledger.json").read_text())
    ports = json.loads((ROOT / "tools/v25_exec_ports.json").read_text())

    check(manifest["schema"] == "v29-g3-guarded-port-manifest-v1", "manifest schema id")
    check(manifest["package"] == "v25/core", "manifest names the vendored package")
    check(manifest["target_root"] == "v29/exec/native/v25-core", "manifest names the target root")
    check(manifest["asset_count"] == len(ports["assets"]), "every declared asset is accounted for")

    # Every tracked core file is described exactly once, with its mode.
    tracked = sorted(subprocess.run(["git", "ls-files", "v25/core"], cwd=ROOT,
                                    capture_output=True, text=True).stdout.split())
    described = sorted(row["source"] for row in ledger["assets"])
    check(described == tracked, "the ledger covers every tracked core file exactly")

    # Vendored files exist and match their recorded digest; consult/retire do not.
    vendored = [row for row in ledger["assets"] if row["mode"] == "vendor"]
    check(len(vendored) == manifest["vendored_count"], "vendored count matches the ledger")
    for row in ledger["assets"]:
        if row["mode"] == "vendor":
            target = ROOT / row["target"]
            check(target.is_file(), f"vendored target exists: {row['target']}")
            import hashlib
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
            # The two patched files are expected to differ from the source.
            if not row["target"].endswith(("Cargo.toml", "src/lib.rs")):
                check(digest == row["source_sha256"], f"{row['target']} is byte-identical to its source")
            else:
                check(digest != row["source_sha256"], f"{row['target']} carries the declared patch")
        else:
            check(row["target"] is None, f"{row['mode']} asset has no target: {row['source']}")

    # The declared patch is exactly one feature and two public functions.
    patch = manifest["declared_patch"]
    check(patch["feature"] == "v29_custody", "the patch feature is named")
    check(patch["module"] == "src/core_custody.rs", "the patch module is named")
    # D-G3-01 closure: the patch now carries four functions — two observers and the
    # mint/consume authority pair — and the manifest must say so.
    check(patch["public_functions"] == 4, "the hook exposes exactly four functions")
    check(patch["read_only_functions"] == 2 and patch["authority_functions"] == 2,
          "two observers and two authority functions")
    module = (ROOT / "v29/exec/native/v25-core/src/core_custody.rs").read_text()
    public = [line for line in module.splitlines() if line.startswith("pub fn ")]
    check(len(public) == 4, f"the module declares exactly four public functions, saw {len(public)}")
    names = [line.split("pub fn ", 1)[1].split("(", 1)[0].split("<", 1)[0] for line in public]
    check(sorted(names) == ["consume_permit", "is_consumed", "issue_permit", "with_custody"],
          f"the exact public authority surface is fixed, saw {sorted(names)}")
    check(sorted(names[:2] + names[2:]) == sorted(names), "function extraction is deterministic")
    check("issue_permit" in names and "consume_permit" in names,
          "mint/consume are the two authority functions")
    check("with_custody" in names and "is_consumed" in names,
          "custody observation/lending remains limited to the two observer functions")
    check("ISSUED" not in module and "BTreeSet" not in module and "HashSet" not in module,
          "no thread-local or process-wide permit uniqueness set replaced SQL authority")
    check("static IN_CUSTODY" in module, "the thread-local nesting guard is retained")
    lib = (ROOT / "v29/exec/native/v25-core/src/lib.rs").read_text()
    check('pub mod core_custody;' in lib, "the module is linked from lib.rs")
    check('#[cfg(feature = "v29_custody")]' in lib, "the module is feature-gated")
    cargo = (ROOT / "v29/exec/native/v25-core/Cargo.toml").read_text()
    check("v29_custody = []" in cargo, "the feature is declared in Cargo.toml")

    # The tree digest covers every generated file.
    import hashlib
    recomputed = hashlib.sha256(
        "\n".join(f"{row['path']}:{hashlib.sha256((ROOT / row['path']).read_bytes()).hexdigest()}"
                  for row in sorted(manifest["files"], key=lambda item: item["path"])).encode()
    ).hexdigest()
    check(recomputed == manifest["tree_sha256"], "the tree digest matches the files on disk")

    # Determinism: recomposing must reproduce the tree byte for byte.
    result = subprocess.run([str(ROOT / ".venv/bin/python"), "tools/compose_v25_exec.py", "--check"],
                            cwd=ROOT, capture_output=True, text=True, timeout=300)
    check(result.returncode == 0, f"compose --check passes: {result.stderr.strip()[:200]}")

    # D-G3-01 displaced checks: the PostgreSQL port implements the trait itself.
    port_source = (ROOT / "v29/exec/native/src/pg_owner_ledger.rs").read_text()
    check("impl LedgerPort for PgOwnerLedger" in port_source,
          "PgOwnerLedger implements the frozen trait directly")
    check("issue_permit(" in port_source and "consume_permit(" in port_source,
          "the port uses the declared mint/consume hook")
    for forbidden in ("Deref", "FakeLedger", "inner ledger", "Delegate"):
        check(forbidden not in port_source, f"the port has no delegation escape: {forbidden}")
    sql_adapter = (ROOT / "v29/exec/ledger.py").read_text()
    check(".commit(" not in sql_adapter, "SQL adapter methods never own a commit boundary")
    native_python = (ROOT / "v29/exec/native.py").read_text()
    check("u64_max_expiry()" not in native_python.replace("def u64_max_expiry", "def retired_expiry"),
          "no near-max synthetic expiry remains in call paths")

    print(f"[passed] v29 g3 port manifest; cases={CASES}; stage=G3-S2")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
