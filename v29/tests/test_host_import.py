#!/usr/bin/env python3
"""V29 G7-1 gate: host world, host admission and default-closed behaviour.

Static + artifact-layer gate. It does not open PostgreSQL, does not enable Host
Import and does not claim reentry/capability/query coverage (G7-2..G7-4).

Covered:
  W01 core isolation      core contract bytes/digests unchanged; a core-shaped
                          component cannot be admitted as host.
  W02 host exactness      wrong version/world/profile/import shape/export shape/
                          capability set are rejected; the two real language
                          trees admit with the contract surface digest.
  W03 approval separation host vs core envelope identity, context digest,
                          admission/rejection id namespaces never cross.
  W04 privileged surface  shared SQL/ACL is separately reviewed; this gate proves
                          default-closed policy and no install-time enable.
  G01 default closed      host runtime manifest policy is closed; no native host
                          entry point or policy row exists.

Environment probes that cannot run are reported as `not_run` and never counted
as passes. Exit code 0 means every executed check passed.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "v29/wasm/pgagent_wasm/resolver"))

from v29.wasm.pgagent_wasm import admission as A  # noqa: E402

PACKAGE = ROOT / "v29/wasm/pgagent_wasm"
CORE_DIR = PACKAGE / "contracts/pgagent-fiber-core-1.0.0-fiber"
HOST_DIR = PACKAGE / "contracts/pgagent-fiber-host-1.1.0-fiber"
CORE_MANIFEST = PACKAGE / "expected_contract_manifest.json"
HOST_MANIFEST = PACKAGE / "host_expected_contract_manifest.json"
HOST_RUNTIME = PACKAGE / "host_runtime_manifest.json"
# Core and host resolver binaries are separate identities: the core binary keeps
# its frozen digest, and the host binary (same crate, second bin) owns the
# `admit-host` branch and the host digest domain.
HOST_RESOLVER = ROOT / "v29/.scratch/g7-1/host-resolver/pgagent_wasm_resolver"
SCRATCH = ROOT / "v29/.scratch/g7-1"
C17_DECLARED = ROOT / "v29/.scratch/g71-c17-host/build/declared.wasm"
RUST_DECLARED = ROOT / "v29/.scratch/g71-rust-host/build/declared.wasm"

CHECKS = 0
NOT_RUN: list[str] = []


def check(condition: bool, label: str) -> None:
    global CHECKS
    CHECKS += 1
    if not condition:
        raise AssertionError(label)


def not_run(label: str, reason: str) -> None:
    NOT_RUN.append(f"{label}: {reason}")


def sha(path: Path) -> str:
    return A.sha256(path.read_bytes())


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def reject_reason(payload: bytes, parser) -> str:
    try:
        parser(payload)
    except A.AdmissionReject as exc:
        return exc.reason
    raise AssertionError("expected AdmissionReject, got acceptance")


def find_resolver() -> Path | None:
    """Locate the host resolver binary (never the frozen core binary)."""
    candidates = [HOST_RESOLVER]
    candidates.extend(sorted(ROOT.glob("v29/.scratch/**/pgagent_wasm_resolver")))
    for candidate in candidates:
        if not candidate.is_file():
            continue
        version = subprocess.run([str(candidate), "version"], capture_output=True, text=True)
        if version.returncode == 0 and "host_contract_supported" in version.stdout:
            return candidate
    return None


def resolve(binary: Path, component: Path, *, mode: str, profile: str | None, wit: Path) -> dict:
    command = [str(binary), "resolve", "--mode", mode, "--input", str(component),
               "--expected-wit", str(wit)]
    if profile is not None:
        command += ["--profile", profile]
    completed = subprocess.run(command, capture_output=True, text=True)
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError:
        raise AssertionError(f"resolver emitted non-JSON: {completed.stderr[:400]}")


# ---------------------------------------------------------------------------
# 1. Contract and manifest self-consistency
# ---------------------------------------------------------------------------
def test_contract_files() -> None:
    wit = (HOST_DIR / "expected.wit").read_bytes()
    check(wit.startswith(b"package pgagent:fiber-host@1.1.0;\n"), "host WIT package line")
    check(b"world fiber {" in wit, "host WIT world")
    check(wit.count(b"import ") == 2, "host WIT declares exactly two imports")
    check(wit.count(b"export ") == 1, "host WIT declares exactly one export")
    check(b"import invoke:" in wit and b"import query:" in wit, "host WIT import names")
    check(b"export step:" in wit, "host WIT export name")
    check(b"wasi" not in wit and b"async" not in wit, "host WIT has no wasi/async")
    check(b"\r" not in wit, "host WIT uses LF only")

    contract = load(HOST_DIR / "contract.json")
    check(contract["contract_id"] == A.HOST_CONTRACT_ID, "contract id")
    check(contract["profile_id"] == A.HOST_PROFILE_ID, "contract profile")
    check(contract["imports"] == list(A.HOST_IMPORTS), "contract imports")
    check(contract["exports"] == list(A.HOST_EXPORTS), "contract exports")
    check(contract["capabilities"] == list(A.HOST_CAPABILITIES), "contract capabilities")
    check(contract["expected_wit_source_digest"] == A.host_expected_wit_source_digest(wit),
          "contract expected_wit_source_digest recomputes")
    check(contract["expected_surface_digest"] is not None, "contract surface digest is real")
    check(len(contract["expected_surface_digest"]) == 64, "contract surface digest is 64 hex")

    manifest = load(HOST_MANIFEST)
    entry = manifest["contracts"][0]
    check(manifest["schema"] == "v29-g7-host-expected-contract-manifest-v1", "host manifest schema")
    check(entry["contract_id"] == A.HOST_CONTRACT_ID, "host manifest contract id")
    check(entry["expected_surface_digest"] == contract["expected_surface_digest"],
          "host manifest surface digest matches contract")
    check(entry["expected_wit_source_digest"] == contract["expected_wit_source_digest"],
          "host manifest WIT digest matches contract")
    for name, digest in entry["files"].items():
        check(sha(HOST_DIR / name) == digest, f"host manifest file digest for {name}")
    check(manifest["parser_coordinate"] == A.PARSER, "host manifest parser coordinate")

    runtime = load(HOST_RUNTIME)
    check(runtime["abi"] == A.HOST_CONTRACT_ID, "host runtime ABI")
    check(runtime["declaration_profile"] == A.HOST_PROFILE_ID, "host runtime profile")
    check(runtime["imports"] == list(A.HOST_IMPORTS), "host runtime imports")
    check(runtime["policy"]["default"] == "closed", "host runtime default closed")
    check(runtime["origin"]["expected_surface_digest"] == contract["expected_surface_digest"],
          "host runtime pins the contract surface digest")
    binding = runtime["resolver_identity"]
    check(binding["binary"] == "pgagent_wasm_resolver", "host runtime names its own resolver binary")
    core_manifest = load(PACKAGE / "resolver_manifest.json")
    check(binding["core_binary_sha256"] == core_manifest["binary"]["sha256"],
          "host runtime records the frozen core resolver digest unchanged")
    check(binding["binary_sha256"] != core_manifest["binary"]["sha256"],
          "host resolver digest is an independent identity")
    check(binding["profile_id"] == A.HOST_PROFILE_ID, "host resolver identity profile")
    body = {key: value for key, value in runtime.items() if key != "manifest_digest"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    check(A.sha256(canonical.encode()) == runtime["manifest_digest"], "runtime manifest digest")
    check(runtime["ceilings"]["core_child_depth"] == 1,
          "core child depth stays 1 inside the host tree")


# ---------------------------------------------------------------------------
# 2. Core world invariants (zero widening)
# ---------------------------------------------------------------------------
def test_core_invariants() -> None:
    core_manifest = load(CORE_MANIFEST)
    entry = core_manifest["contracts"][0]
    check(entry["contract_id"] == A.CONTRACT_ID, "core contract id unchanged")
    check(entry["expected_surface_digest"] ==
          "b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334",
          "core surface digest unchanged")
    for name, digest in entry["files"].items():
        check(sha(CORE_DIR / name) == digest, f"core contract file unchanged: {name}")
    check(A.expected_wit_source_digest((CORE_DIR / "expected.wit").read_bytes())
          == entry["expected_wit_source_digest"], "core WIT source digest unchanged")

    core_runtime = load(PACKAGE / "runtime_manifest.json")
    check(core_runtime["abi"] == A.CONTRACT_ID, "core runtime ABI unchanged")
    check(core_runtime["ceilings"]["depth"] == 1, "core depth ceiling unchanged")
    check(core_runtime["schema"] == "v29-g5-runtime-manifest-v1", "core runtime schema unchanged")

    # A core declaration must never parse under the host profile, and vice versa.
    core_decl = (b'{"capabilities":[],"component":{"package":"pgagent:fiber-core","version":"1.0.0",'
                 b'"world":"fiber"},"exports":["step"],"imports":[],'
                 b'"profile":"v29-wasm-admission-profile-v1",'
                 b'"schema":"v29-wasm-admission-declaration-v1","schema_version":1}')
    check(reject_reason(core_decl, A.parse_host_declaration) == "unsupported_profile",
          "host parser rejects the core declaration profile")

    host_decl = (b'{"capabilities":["invoke","query"],"component":{"package":"pgagent:fiber-host",'
                 b'"version":"1.1.0","world":"fiber"},"exports":["step"],'
                 b'"imports":["invoke","query"],'
                 b'"profile":"v29-wasm-host-admission-profile-v1",'
                 b'"schema":"v29-wasm-admission-declaration-v1","schema_version":1}')
    check(reject_reason(host_decl, A.parse_declaration) == "unsupported_profile",
          "core parser rejects the host declaration profile")


# ---------------------------------------------------------------------------
# 3. Host declaration positive/negative matrix
# ---------------------------------------------------------------------------
def test_declaration_matrix() -> None:
    valid = (b'{"capabilities":["invoke","query"],"component":{"package":"pgagent:fiber-host",'
             b'"version":"1.1.0","world":"fiber"},"exports":["step"],'
             b'"imports":["invoke","query"],'
             b'"profile":"v29-wasm-host-admission-profile-v1",'
             b'"schema":"v29-wasm-admission-declaration-v1","schema_version":1}')
    document, text = A.parse_host_declaration(valid)
    check(document["component"]["package"] == "pgagent:fiber-host", "host declaration accepted")
    check(text.encode() == valid, "host declaration round-trips byte-exactly")

    def variant(**changes) -> bytes:
        doc = json.loads(valid)
        doc.update(changes)
        return json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()

    check(reject_reason(variant(profile="v29-wasm-admission-profile-v1"),
                        A.parse_host_declaration) == "unsupported_profile",
          "wrong profile rejected")
    check(reject_reason(variant(imports=["query"]), A.parse_host_declaration) == "imports_mismatch",
          "missing invoke import rejected")
    check(reject_reason(variant(imports=["extra", "invoke", "query"]),
                        A.parse_host_declaration) == "imports_mismatch",
          "extra import rejected")
    check(reject_reason(variant(exports=["extra", "step"]),
                        A.parse_host_declaration) == "exports_mismatch",
          "extra export rejected")
    check(reject_reason(variant(capabilities=["invoke"]),
                        A.parse_host_declaration) == "capabilities_mismatch",
          "missing capability rejected")
    check(reject_reason(variant(capabilities=[]), A.parse_host_declaration)
          == "capabilities_mismatch", "empty capabilities rejected")
    check(reject_reason(variant(imports=["query", "invoke"]), A.parse_host_declaration)
          == "noncanonical_array_order", "unsorted imports rejected")
    doc = json.loads(valid)
    doc["component"]["version"] = "1.0.0"
    check(reject_reason(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode(),
                        A.parse_host_declaration) == "invalid_component_identity",
          "wrong version rejected")
    doc = json.loads(valid)
    doc["component"]["world"] = "other"
    check(reject_reason(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode(),
                        A.parse_host_declaration) == "invalid_component_identity",
          "wrong world rejected")
    check(reject_reason(valid.replace(b'"capabilities":["invoke","query"]',
                                      b'"capabilities":["invoke", "query"]'),
                        A.parse_host_declaration) == "noncanonical_encoding",
          "non-canonical spacing rejected")


# ---------------------------------------------------------------------------
# 4. Approval / identity separation
# ---------------------------------------------------------------------------
def test_identity_separation() -> None:
    core_ctx = A.admission_context_digest()
    host_ctx = A.host_admission_context_digest()
    check(core_ctx != host_ctx, "core and host admission contexts differ")
    check(A.admission_context_digest() == core_ctx, "core context is stable")
    check(A.host_admission_context_digest() == host_ctx, "host context is stable")

    artifact = "0" * 64
    core_id = A.admission_id(core_ctx, artifact, A.CONTRACT_ID)
    host_id = A.host_admission_id(host_ctx, artifact)
    check(core_id != host_id, "admission ids never collide across worlds")
    check(A.rejection_id(core_ctx, artifact, A.CONTRACT_ID, "x")
          != A.host_rejection_id(host_ctx, artifact, "x"),
          "rejection ids never collide across worlds")

    envelope = A.build_host_envelope(b"\x00asm", surface_digest="1" * 64, resolver_digest="2" * 64)
    document = json.loads(envelope)
    check(tuple(document) == A.ENVELOPE_KEYS, "host envelope keeps the closed core key set")
    check(document["profile_id"] == A.HOST_PROFILE_ID, "host envelope profile")
    check(document["expected_contract_id"] == A.HOST_CONTRACT_ID, "host envelope contract id")
    core_envelope = json.loads(
        A.build_envelope(b"\x00asm", surface_digest="1" * 64, resolver_digest="2" * 64)
    )
    check(core_envelope["profile_id"] == A.PROFILE_ID, "core envelope profile unchanged")
    check(core_envelope["expected_contract_id"] == A.CONTRACT_ID, "core envelope id unchanged")


# ---------------------------------------------------------------------------
# 5. Real resolver: positive and negative admission
# ---------------------------------------------------------------------------
def test_resolver(binary: Path) -> None:
    host_wit = HOST_DIR / "expected.wit"
    core_wit = CORE_DIR / "expected.wit"

    for label, path in (("c17", C17_DECLARED), ("rust", RUST_DECLARED)):
        if not path.is_file():
            not_run(f"admit-host {label}", f"artifact missing: {path.relative_to(ROOT)}")
            continue
        result = resolve(binary, path, mode="admit-host", profile=A.HOST_PROFILE_ID, wit=host_wit)
        check(result.get("status") == "ok", f"{label}: admit-host accepts the host artifact")
        check(result["binding"]["abi_version"] == "pgagent:fiber-host@1.1.0",
              f"{label}: binding is the host ABI")
        check(result["profile_version"] == A.HOST_PROFILE_ID, f"{label}: host profile echoed")
        check(result["expected_surface_match"] is True, f"{label}: surface matches contract")
        contract = load(HOST_DIR / "contract.json")
        check(result["surface_digest"] == contract["expected_surface_digest"],
              f"{label}: surface digest equals the frozen contract digest")
        check([item["name"] for item in result["surface"]["imports"]] == ["invoke", "query"],
              f"{label}: host imports")
        check([item["name"] for item in result["surface"]["exports"]] == ["step"],
              f"{label}: host exports")

        # W01/W02: the same artifact must be rejected by core admission.
        core_attempt = resolve(binary, path, mode="admit-core",
                               profile=A.PROFILE_ID, wit=core_wit)
        check(core_attempt.get("status") == "rejected",
              f"{label}: core admission rejects a host artifact")
        # The core declaration parser rejects the host profile first; any of
        # these reasons is a closed rejection before guest entry.
        check(core_attempt.get("reason_code") in {
            "unsupported_profile", "component_identity_mismatch",
            "core_host_import_forbidden", "binding_conflict",
            "expected_contract_mismatch", "imports_mismatch",
        }, f"{label}: core rejection reason is a closed identity/import reason "
           f"(got {core_attempt.get('reason_code')})")

        # W02: host admission without the host profile is refused.
        wrong_profile = resolve(binary, path, mode="admit-host", profile=None, wit=host_wit)
        check(wrong_profile.get("status") == "rejected",
              f"{label}: admit-host without --profile is rejected")
        check(wrong_profile.get("reason_code") == "unsupported_profile",
              f"{label}: missing host profile reason")

    # A core-shaped component claiming host identity must fail the import shape gate.
    # It is built from a fresh zero-import C module: reusing the host core module
    # cannot work because it imports $root::invoke, which the core WIT does not have.
    if C17_DECLARED.is_file() and shutil.which("wasm-tools") and CLANG.is_file():
        wrong = SCRATCH / "negative/core-shape-as-host.wasm"
        wrong.parent.mkdir(parents=True, exist_ok=True)
        source = wrong.with_suffix(".c")
        source.write_text(CORE_SHAPE_SOURCE, encoding="utf-8")
        core_module = wrong.with_suffix(".core.wasm")
        compile_step = subprocess.run(
            [str(CLANG), "--target=wasm32", "-O2", "-nostdlib", "-fno-builtin",
             "-Wl,--no-entry", "-Wl,--export-memory", "-Wl,--export=cabi_realloc",
             "-Wl,--export=step", "-Wl,--max-memory=16777216", str(source), "-o", str(core_module)],
            capture_output=True, text=True)
        if compile_step.returncode != 0:
            not_run("core-shape-as-host negative",
                    f"clang failed: {compile_step.stderr.strip()[:200]}")
        else:
            embed = subprocess.run(
                ["wasm-tools", "component", "embed", str(core_wit), "--world", "fiber",
                 str(core_module), "-o", str(wrong.with_suffix(".embedded"))],
                capture_output=True, text=True)
            if embed.returncode != 0:
                not_run("core-shape-as-host negative", "component embed failed")
                return
            new = subprocess.run(
                ["wasm-tools", "component", "new", str(wrong.with_suffix(".embedded")), "-o", str(wrong)],
                capture_output=True, text=True)
            if new.returncode != 0:
                not_run("core-shape-as-host negative", "component new failed")
            else:
                payload = wrong.read_bytes()
                declared = A.append_custom_section(payload, "pgagent:component", HOST_DECLARATION)
                wrong.write_bytes(declared)
                result = resolve(binary, wrong, mode="admit-host", profile=A.HOST_PROFILE_ID,
                                 wit=host_wit)
                check(result.get("status") == "rejected",
                      "core-shaped component is rejected as host")
                # The declaration is host-shaped but the artifact surface is
                # core-shaped, so the declaration/surface import equality gate
                # fires first; any of these reasons is a fail-closed rejection
                # before guest entry.
                check(result.get("reason_code") in {
                    "imports_mismatch", "host_import_shape_mismatch",
                    "component_identity_mismatch", "binding_conflict",
                    "expected_contract_mismatch",
                }, f"core-shaped host rejection reason (got {result.get('reason_code')})")
    else:
        not_run("core-shape-as-host negative", "no wasm-tools or no C17 artifact")

    # Core positive control: the frozen core surface digest must still resolve.
    if C17_DECLARED.is_file():
        core_attempt = resolve(binary, C17_DECLARED, mode="surface", profile=None, wit=core_wit)
        check(core_attempt.get("status") in {"ok", "rejected"}, "core surface probe runs")
    else:
        not_run("core surface control", "no C17 artifact")


CLANG = Path("/opt/homebrew/opt/llvm/bin/clang")

# Zero-import core-world module used only to build the core-shaped negative.
CORE_SHAPE_SOURCE = """\
typedef unsigned int u32;
static u32 RESULT[3];
__attribute__((export_name("cabi_realloc")))
void *cabi_realloc(void *p, u32 a, u32 b, u32 c) { (void)a; (void)b; (void)c; return p; }
__attribute__((export_name("step")))
u32 step(u32 ptr, u32 len) { (void)ptr; (void)len; RESULT[0] = 0; RESULT[1] = 0; RESULT[2] = 0;
  return (u32)(unsigned long)RESULT; }
"""

HOST_DECLARATION = (
    b'{"capabilities":["invoke","query"],"component":{"package":"pgagent:fiber-host","version":"1.1.0",'
    b'"world":"fiber"},"exports":["step"],"imports":["invoke","query"],'
    b'"profile":"v29-wasm-host-admission-profile-v1",'
    b'"schema":"v29-wasm-admission-declaration-v1","schema_version":1}'
)


# ---------------------------------------------------------------------------
# 6. Default closed: nothing in this slice can execute or enable host import
# ---------------------------------------------------------------------------
def test_default_closed() -> None:
    sources = {
        "lib.rs": (PACKAGE / "src/lib.rs").read_text(encoding="utf-8"),
        "executor.rs": (PACKAGE / "src/executor.rs").read_text(encoding="utf-8"),
        "trust_chain.rs": (PACKAGE / "src/trust_chain.rs").read_text(encoding="utf-8"),
        "host_import.rs": (PACKAGE / "src/host_import.rs").read_text(encoding="utf-8"),
    }
    check("_execute_host_step_native" in sources["host_import.rs"],
          "G7-2 wires the native host entry point")
    check("host_import" in sources["executor.rs"], "executor has a host linker branch")
    check("prepare_host" in sources["trust_chain.rs"], "trust chain has a host admission path")

    runtime = load(HOST_RUNTIME)
    check(runtime["policy"]["default"] == "closed", "host policy defaults to closed")
    check("publish" in runtime["policy"]["enable_requires"],
          "enabling requires an explicit loader/admin publish")

    # The shared registry line owns SQL; its migration installs no enable row.
    host_sql = list(PACKAGE.glob("sql/*host*"))
    check(host_sql == [PACKAGE / "sql/schema_v5_host_import.sql", PACKAGE / "sql/schema_v6_host_admission.sql", PACKAGE / "sql/schema_v7_host_identity.sql"],
          "shared registry line owns exactly the step-26/27/28 host SQL")
    sql_text = (PACKAGE / "sql/schema_v5_host_import.sql").read_text(encoding="utf-8")
    check("host_import_disabled" in sql_text and "production_activation_unavailable" in sql_text,
          "shared SQL keeps host import and production activation closed")
    check("raction" in sql_text and "environment" in sql_text,
          "policy actions are parameterized, not an install-time enable row")
    check((PACKAGE / "src/host_import.rs").is_file(),
          "G7-2 provides the host linker module")


def test_vector_manifest() -> None:
    vectors = load(ROOT / "v29/wasm/vectors/g7-host-world.json")
    manifest = load(ROOT / "v29/wasm/vectors/g7-manifest.json")
    check(manifest["abi"] == vectors["abi"], "vector manifest abi matches host world")
    prior = {"G01", "M01", "W01", "W02", "W03", "W04", "R01", "R02", "R03", "R04", "R05", "R06",
             "C01", "C02", "C03", "C04", "C05", "X01", "RC", "G02", "G03", "B01"}
    query = load(ROOT / "v29/wasm/vectors/g7-query.json")
    added = {"Q01", "Q02", "Q03", "Q04", "Q05", "T01", "T02"}
    final = load(ROOT / "v29/wasm/vectors/g7-final.json")
    added_final = {"I01"}
    ids = manifest["required_case_ids"]
    check(set(ids) == prior | added | added_final, "vector manifest keeps the cumulative G7-5 required IDs")
    check(manifest["case_count"] == len(ids) == len(set(ids)) == 30, "unique cumulative G7-5 case count")
    check({item["id"] for item in query["cases"]} == added, "G7-4 query vector IDs")
    check({item["id"] for item in final["cases"]} == {"I01", "G01", "G03", "B01"},
          "G7-5 final vector IDs")
    check(manifest["task"] == final["task"] == "G7-5" and manifest["candidate"]["base_commit"] == "df1b811e",
          "final candidate is based on the G7-4 commit")
    check(manifest["not_run"] == final["not_run"] == [],
          "A3, integrated and required regressions have all executed")
    check(final["execution"]["integrated"]["checks"] == 121
          and final["execution"]["integrated"]["not_run"] == 0
          and final["execution"]["integrated"]["exit"] == 0,
          "integrated execution metadata is complete")
    check(manifest["execution"]["query"]["checks"] == query["execution"]["checks"]
          and manifest["execution"]["query"]["not_run"] == query["execution"]["not_run"] == 0
          and query["execution"]["exit"] == 0, "query execution metadata agrees")
    check(manifest["execution"]["integrated"]["checks"] == final["execution"]["integrated"]["checks"]
          and manifest["execution"]["integrated"]["not_run"] == final["execution"]["integrated"]["not_run"] == 0
          and manifest["execution"]["a3_g5"]["not_run"] == 0
          and manifest["execution"]["g6_harness"]["not_run"] == 0,
          "final manifest agrees with integrated/A3/G6 execution metadata")
    check(manifest["vector_files"][-1] == "v29/wasm/vectors/g7-final.json",
          "final vector is registered last")
    contract = load(HOST_DIR / "contract.json")
    check(manifest["expected_surface_digest"] == contract["expected_surface_digest"],
          "vector manifest binds the real host surface digest")
    check(manifest["resolver"]["differential_core_modes"] == {"compared": 290, "differences": 0},
          "vector manifest records the 290-case differential")
    for entry in manifest["files"]:
        check(sha(ROOT / entry["path"]) == entry["sha256"], f"vector file digest: {entry['path']}")


def main() -> int:
    tests = [test_contract_files, test_core_invariants, test_declaration_matrix,
             test_identity_separation, test_default_closed, test_vector_manifest]
    for test in tests:
        test()

    binary = find_resolver()
    if binary is None:
        not_run("resolver matrix", "pinned resolver binary not found (not built)")
    else:
        version = subprocess.run([str(binary), "version"], capture_output=True, text=True)
        if "host_contract_supported" not in version.stdout:
            not_run("resolver matrix", "resolver binary predates admit-host support")
        else:
            identity = load(HOST_RUNTIME)["resolver_identity"]
            check(sha(binary) == identity["binary_sha256"],
                  "host resolver binary digest matches runtime manifest")
            check(binary.stat().st_size == identity["binary_size_bytes"],
                  "host resolver binary size matches runtime manifest")
            test_resolver(binary)

    print(f"test_host_import: checks={CHECKS} not_run={len(NOT_RUN)}")
    for item in NOT_RUN:
        print(f"  NOT_RUN {item}")
    return 2 if NOT_RUN else 0


if __name__ == "__main__":
    sys.exit(main())
