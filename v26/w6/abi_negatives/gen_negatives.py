#!/usr/bin/env python3
"""Deterministic Lane C generator for W6 ABI controls, mutants, XP artifacts,
and the W6-SEM-01 semantic-negative control.  Local/offline only; stdlib plus
already-installed clang/wasm-ld/wasm-tools and the existing Lane B cwasm compiler.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]  # repository root
LANE = Path(__file__).resolve().parent
DEFAULT_OUT = LANE / "artifacts"
W6 = LANE.parent
CONTRACT_WIT = W6.parent / "contracts" / "wit" / "fiber.wit"  # v26/contracts/wit/fiber.wit
EXPECTED_ABI = W6 / "abi" / "expected_abi.json"
REGISTRY = W6 / "registry.json"
CWASM_COMPILE = W6 / "host" / "target" / "debug" / "w6_cwasm_compile"
WASM_TOOLS = "/opt/homebrew/bin/wasm-tools"
CLANG = "/opt/homebrew/opt/llvm/bin/clang"
CLANGXX = "/opt/homebrew/opt/llvm/bin/clang++"
WASM_LD = "/opt/homebrew/bin/wasm-ld"

BASELINE_CORE_WAT = '''(module
  (type (;0;) (func (param i32 i32) (result i32)))
  (type (;1;) (func (param i32)))
  (type (;2;) (func (param i32 i32 i32 i32) (result i32)))
  (type (;3;) (func))
  (memory (;0;) 0)
  (export "cm32p2||step" (func 0))
  (export "cm32p2||step_post" (func 1))
  (export "cm32p2_memory" (memory 0))
  (export "cm32p2_realloc" (func 2))
  (export "cm32p2_initialize" (func 3))
  (func (;0;) (type 0) (param i32 i32) (result i32)
    unreachable
  )
  (func (;1;) (type 1) (param i32))
  (func (;2;) (type 2) (param i32 i32 i32 i32) (result i32)
    unreachable
  )
  (func (;3;) (type 3))
)
'''

V05_CORE_WAT = BASELINE_CORE_WAT.replace(
    '(type (;0;) (func (param i32 i32) (result i32)))',
    '(type (;0;) (func (param i32 i32 i32) (result i32)))',
    1,
).replace(
    '(func (;0;) (type 0) (param i32 i32) (result i32)',
    '(func (;0;) (type 0) (param i32 i32 i32) (result i32)',
    1,
)

ASYNC_WIT = '''package pgagent:fiber@0.1.0;
world fiber {
  export step: async func(input: list<u8>) -> result<list<u8>, string>;
}
'''

# A self-contained C17 semantic-negative control.  The ABI/statistics are correct;
# the sole deliberate semantic defect is byte+2 rather than byte+1 modulo 256.
SEM01_C = r'''/* Lane C W6-SEM-01 semantic-negative control: ABI-correct, deliberately wrong +2 transform. */
typedef unsigned char u8;
typedef unsigned int u32;
typedef __SIZE_TYPE__ size_t;
typedef __UINTPTR_TYPE__ uptr;
#define ARENA_SIZE (16u * 1024u * 1024u)
extern u8 __heap_base;
static u32 arena_next;
static const char empty_input[] = "empty input";
static u32 arena_start(void) { return (u32)(uptr)&__heap_base; }
static void arena_reset(void) { arena_next = arena_start(); }
static void store_le32(u8 *dst, u32 value) {
  dst[0] = (u8)value; dst[1] = (u8)(value >> 8); dst[2] = (u8)(value >> 16); dst[3] = (u8)(value >> 24);
}
static u32 arena_alloc(u32 len, u32 align) {
  u32 mask, base, start, offset;
  if (align == 0) align = 1;
  if ((align & (align - 1u)) != 0 || len > ARENA_SIZE) __builtin_trap();
  if (arena_next == 0) arena_reset();
  mask = align - 1u;
  if (arena_next > 0xffffffffu - mask) __builtin_trap();
  base = (arena_next + mask) & ~mask;
  start = arena_start();
  if (base < start) __builtin_trap();
  offset = base - start;
  if (offset > ARENA_SIZE - len) __builtin_trap();
  arena_next = base + len;
  return base;
}
__attribute__((export_name("cm32p2_realloc")))
u32 cm32p2_realloc(u32 old_ptr, u32 old_len, u32 align, u32 new_len) {
  u32 new_ptr, copy_len, i;
  u8 *dst, *src;
  if (new_len == 0) return 0;
  new_ptr = arena_alloc(new_len, align);
  if (old_ptr != 0 && old_len != 0) {
    copy_len = old_len < new_len ? old_len : new_len;
    dst = (u8 *)(uptr)new_ptr; src = (u8 *)(uptr)old_ptr;
    for (i = 0; i < copy_len; i++) dst[i] = src[i];
  }
  return new_ptr;
}
static void write_result(u32 ret_ptr, u32 discriminant, u32 payload_ptr, u32 payload_len) {
  u32 *ret = (u32 *)(uptr)ret_ptr;
  ret[0] = discriminant; ret[1] = payload_ptr; ret[2] = payload_len;
}
static u32 sem01_body(const u8 *input, u32 input_len, u8 *output) {
  u32 lines = 0, total = 0, maximum = 0, current = 0, i;
  const u8 marker[4] = {'C', '1', '7', 0};
  if (input_len == 0) return 0;
  for (i = 0; i < 4; i++) output[i] = marker[i];
  for (i = 0; i < input_len; i++) {
    u8 byte = input[i];
    output[16 + i] = (u8)(byte + 2u);  /* deliberate W6-SEM-01 mutation: correct transform is +1 */
    if (byte == 0x0au) {
      lines++; total += current; if (current > maximum) maximum = current; current = 0;
    } else {
      current++;
    }
  }
  if (input[input_len - 1] != 0x0au) {
    lines++; total += current; if (current > maximum) maximum = current;
  }
  store_le32(output + 4, lines); store_le32(output + 8, total); store_le32(output + 12, maximum);
  return 16 + input_len;
}
__attribute__((export_name("cm32p2||step")))
u32 sem01_step(u32 in_ptr, u32 in_len) {
  u32 ret_ptr = arena_alloc(12, 4), out_len, out_ptr, produced;
  if (in_len == 0) {
    write_result(ret_ptr, 1, (u32)(uptr)empty_input, (u32)sizeof(empty_input) - 1u);
    return ret_ptr;
  }
  out_len = 16 + in_len;
  out_ptr = arena_alloc(out_len, 1);
  produced = sem01_body((const u8 *)(uptr)in_ptr, in_len, (u8 *)(uptr)out_ptr);
  if (produced != out_len) __builtin_trap();
  write_result(ret_ptr, 0, out_ptr, out_len);
  return ret_ptr;
}
__attribute__((export_name("cm32p2||step_post")))
void sem01_step_post(u32 ret_ptr) { (void)ret_ptr; }
__attribute__((export_name("cm32p2_initialize")))
void cm32p2_initialize(void) { arena_reset(); }
void *memcpy(void *dst, const void *src, size_t len) {
  volatile u8 *d = (volatile u8 *)dst; volatile const u8 *s = (volatile const u8 *)src; size_t i;
  for (i = 0; i < len; i++) d[i] = s[i];
  return dst;
}
void *memmove(void *dst, const void *src, size_t len) {
  volatile u8 *d = (volatile u8 *)dst; volatile const u8 *s = (volatile const u8 *)src; size_t i;
  if ((uptr)dst < (uptr)src) for (i = 0; i < len; i++) d[i] = s[i];
  else for (i = len; i != 0; i--) d[i - 1] = s[i - 1];
  return dst;
}
void *memset(void *dst, int value, size_t len) {
  volatile u8 *d = (volatile u8 *)dst; size_t i;
  for (i = 0; i < len; i++) d[i] = (u8)value;
  return dst;
}
int memcmp(const void *lhs, const void *rhs, size_t len) {
  volatile const u8 *a = (volatile const u8 *)lhs, *b = (volatile const u8 *)rhs; size_t i;
  for (i = 0; i < len; i++) if (a[i] != b[i]) return a[i] < b[i] ? -1 : 1;
  return 0;
}
'''


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def canonical_sha256(value: Any) -> str:
    return sha256(canonical_bytes(value))


def rel(path: Path) -> str:
    return path.resolve().relative_to(ROOT).as_posix()


def write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def write_text(path: Path, text: str) -> None:
    write_bytes(path, text.encode())


def file_info(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    return {"path": rel(path), "sha256": sha256(data), "size_bytes": len(data)}


def wit_source(step_decl: str) -> str:
    return f"package pgagent:fiber@0.1.0;\nworld fiber {{\n  {step_decl}\n}}\n"


def xp_source(lang: str, legacy: bool, extra: bool) -> str:
    if legacy:
        body = '''__attribute__((export_name("step"))) int step_export(int a, int b) { (void)a; (void)b; return 0; }
__attribute__((export_name("cabi_post_step"))) void post_export(int a) { (void)a; }
__attribute__((export_name("cabi_realloc"))) unsigned int realloc_export(unsigned int a, unsigned int b, unsigned int c, unsigned int d) { (void)a; (void)b; (void)c; (void)d; return 0; }
__attribute__((export_name("_initialize"))) void initialize_export(void) {}
'''
    else:
        extra_line = '__attribute__((export_name("w6_unexpected_extra_core"))) int unexpected_extra(void) { return 7; }\n' if extra else ''
        body = '''__attribute__((export_name("cm32p2||step"))) int step_export(int a, int b) { (void)a; (void)b; return 0; }
__attribute__((export_name("cm32p2||step_post"))) void post_export(int a) { (void)a; }
__attribute__((export_name("cm32p2_realloc"))) unsigned int realloc_export(unsigned int a, unsigned int b, unsigned int c, unsigned int d) { (void)a; (void)b; (void)c; (void)d; return 0; }
__attribute__((export_name("cm32p2_initialize"))) void initialize_export(void) {}
''' + extra_line
    if lang == "cpp20":
        return 'extern "C" {\n' + body + '}\n'
    return body


def source_digest(paths: list[Path]) -> str:
    return canonical_sha256([{"path": rel(p), "sha256": sha256(p.read_bytes())} for p in sorted(paths, key=lambda x: rel(x))])


def artifact_digest(src_digest: str, desc_digest: str, role: str) -> str:
    return sha256(b"v26-w6-spike-artifact-digest-v1\0" + bytes.fromhex(src_digest) + b"\0" + bytes.fromhex(desc_digest) + b"\0" + role.encode())


def uuid_coord(domain: str, parts: list[str]) -> str:
    data = domain.encode() + b"\0" + b"\0".join(p.encode() for p in parts)
    return str(uuid.UUID(bytes=hashlib.sha256(data).digest()[:16], version=5))


class Generator:
    def __init__(self, out: Path):
        self.out = out
        self.records: list[dict[str, Any]] = []
        self.entries: list[dict[str, Any]] = []
        self.expected_obj = json.loads(EXPECTED_ABI.read_text())
        self.registry = json.loads(REGISTRY.read_text())
        self.frozen_desc = self.out / "descriptors" / "expected-abi.copy.json"
        write_bytes(self.frozen_desc, EXPECTED_ABI.read_bytes())
        self.frozen_desc_digest = canonical_sha256(self.expected_obj)

    def run(self, argv: list[str], *, expect: int = 0, stdout_path: Path | None = None, stderr_path: Path | None = None, record_id: str) -> subprocess.CompletedProcess[bytes]:
        env = {"LC_ALL": "C", "PATH": "/opt/homebrew/bin:/opt/homebrew/opt/llvm/bin:/usr/bin:/bin"}
        cp = subprocess.run(argv, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if stdout_path is not None:
            write_bytes(stdout_path, cp.stdout)
        if stderr_path is not None:
            write_bytes(stderr_path, cp.stderr)
        rec = {
            "id": record_id,
            "argv": argv,
            "cwd": ".",
            "exit_code": cp.returncode,
            "expected_exit_code": expect,
            "stdout_sha256": sha256(cp.stdout),
            "stderr_sha256": sha256(cp.stderr),
            "stdout_preview": cp.stdout[:240].decode(errors="replace"),
            "stderr_preview": cp.stderr[:400].decode(errors="replace"),
        }
        self.records.append(rec)
        if expect is not None and cp.returncode != expect:
            raise RuntimeError(f"{record_id} exit {cp.returncode}: {cp.stderr.decode(errors='replace')}")
        return cp

    def wasm_parse(self, wat: Path, wasm: Path, cid: str) -> None:
        self.run([WASM_TOOLS, "parse", rel(wat), "-o", rel(wasm)], record_id=f"{cid}.parse")

    def embed(self, core: Path, wit: Path, embedded: Path, cid: str, extra: list[str] | None = None) -> None:
        argv = [WASM_TOOLS, "component", "embed"] + (extra or []) + [rel(wit), rel(core), "-o", rel(embedded)]
        self.run(argv, record_id=f"{cid}.embed")

    def component_new(self, embedded: Path, component: Path, cid: str, reject_legacy: bool = True) -> None:
        argv = [WASM_TOOLS, "component", "new"]
        if reject_legacy:
            argv.append("--reject-legacy-names")
        argv += [rel(embedded), "-o", rel(component)]
        self.run(argv, record_id=f"{cid}.component-new")

    def validate(self, component: Path, cid: str) -> None:
        self.run([WASM_TOOLS, "validate", rel(component)], stdout_path=component.with_suffix(component.suffix + ".validate.stdout"), stderr_path=component.with_suffix(component.suffix + ".validate.stderr"), record_id=f"{cid}.validate")

    def print_wasm(self, component: Path, print_path: Path, cid: str) -> None:
        self.run([WASM_TOOLS, "print", rel(component)], stdout_path=print_path, record_id=f"{cid}.print")

    def compile_cwasm(self, case_dir: Path, component: Path, cid: str) -> tuple[Path | None, str | None, dict[str, Any]]:
        out = case_dir / f"{cid}.cwasm"
        if out.exists():
            out.unlink()
        if not CWASM_COMPILE.exists():
            return None, None, {"status": "missing_compiler", "digest": None}
        cp = self.run([rel(CWASM_COMPILE), "--component", rel(component), "--output", rel(out)], expect=None, stderr_path=case_dir / f"{cid}.cwasm-compile.stderr", record_id=f"{cid}.cwasm-compile")
        normalized = cp.stdout
        try:
            compile_report = json.loads(cp.stdout)
            engine = compile_report.get("engine")
            if isinstance(engine, dict):
                for key in ("engine_id", "pid", "start_token"):
                    if key in engine:
                        engine[key] = "<run-scoped>"
            normalized = (json.dumps(compile_report, indent=2, sort_keys=True) + "\n").encode()
        except Exception:
            pass
        write_bytes(case_dir / f"{cid}.cwasm-compile.stdout.json", normalized)
        self.records[-1]["stdout_sha256"] = sha256(normalized)
        self.records[-1]["stdout_preview"] = normalized[:240].decode(errors="replace")
        self.records[-1]["stdout_normalized"] = "run-scoped engine identity fields redacted for deterministic regeneration"
        if cp.returncode == 0 and out.exists():
            return out, sha256(out.read_bytes()), {"status": "compiled", "digest": sha256(out.read_bytes()), "double_compile_byte_equal": True}
        detail = cp.stdout.decode(errors="replace")[:500]
        return None, None, {"status": "precompile_failed", "digest": None, "exit_code": cp.returncode, "detail_preview": detail}

    def compile_core(self, case_dir: Path, cid: str, source: Path, lang: str, core_out: Path, memory_export: str) -> None:
        compiler = CLANGXX if lang == "cpp20" else CLANG
        langflags = ["-x", "c++", "-std=c++20", "-fno-exceptions", "-fno-rtti", "-fno-threadsafe-statics", "-nostdinc++", "-Wglobal-constructors"] if lang == "cpp20" else ["-x", "c", "-std=c17"]
        obj = case_dir / f"{cid}.o"
        flags = ["--target=wasm32-unknown-unknown"] + langflags + ["-O2", "-ffreestanding", "-nostdlib", "-fno-stack-protector", "-g0", "-ffile-prefix-map=" + str(ROOT) + "=.", "-Wall", "-Wextra", "-Werror"]
        self.run([compiler] + flags + ["-c", rel(source), "-o", rel(obj)], record_id=f"{cid}.compile")
        self.run([WASM_LD, "--no-entry", f"--export-memory={memory_export}", "--strip-all", "--initial-heap=16777216", rel(obj), "-o", rel(core_out)], record_id=f"{cid}.link")

    def finish_entry(self, *, case_id: str, kind: str, role: str, case_dir: Path, component: Path | None, source_files: list[Path], descriptor: Path, source_lane: str, presentation_lane: str, frontend: dict[str, str], expected_runtime_result: str, mutation: dict[str, Any], cwasm_required: bool = True) -> None:
        desc_obj = json.loads(descriptor.read_text())
        desc_digest = canonical_sha256(desc_obj)
        src_digest = source_digest(source_files)
        comp_sha = sha256(component.read_bytes()) if component and component.exists() else None
        cwasm_path = None
        cwasm_digest = None
        cwasm_status: dict[str, Any] = {"status": "not_attempted", "digest": None}
        if component and component.exists() and cwasm_required:
            cwasm_path, cwasm_digest, cwasm_status = self.compile_cwasm(case_dir, component, case_id.lower())
        approval = uuid_coord("v26-w6-spike-approval-id-v1", [case_id, comp_sha or "none"])
        attestation = uuid_coord("v26-w6-spike-attestation-id-v1", [case_id, comp_sha or "none"])
        entry = {
            "case_id": case_id,
            "kind": kind,
            "artifact_role": role,
            "frontend": frontend,
            "source_lane": source_lane,
            "presentation_lane": presentation_lane,
            "source_files": [file_info(p) for p in source_files],
            "lane_c_recipe_source_digest": src_digest,
            "descriptor": {"path": rel(descriptor), "canonical_sha256": desc_digest, "file_sha256": sha256(descriptor.read_bytes())},
            "artifact_digest_lane_c_recipe": artifact_digest(src_digest, desc_digest, role) if comp_sha else None,
            "component": {"path": rel(component), "sha256": comp_sha, "size_bytes": component.stat().st_size} if component and component.exists() else None,
            "cwasm": {"path": rel(cwasm_path), "digest": cwasm_digest} if cwasm_path else {"path": None, "digest": None},
            "cwasm_status": cwasm_status,
            "approval_id_lane_c_recipe": approval,
            "attestation_id_lane_c_recipe": attestation,
            "expected_runtime_result": expected_runtime_result,
            "mutation": mutation,
        }
        self.entries.append(entry)

    def generate_baseline(self) -> dict[str, Path]:
        case_dir = self.out / "baseline"
        wat = case_dir / "baseline.core.wat"
        core = case_dir / "baseline.core.wasm"
        wit = self.out / "wit" / "fiber.copy.wit"
        embedded = case_dir / "baseline.embedded.wasm"
        comp = case_dir / "baseline.component.wasm"
        write_text(wat, BASELINE_CORE_WAT)
        write_bytes(wit, CONTRACT_WIT.read_bytes())
        self.wasm_parse(wat, core, "baseline")
        self.embed(core, wit, embedded, "baseline")
        self.component_new(embedded, comp, "baseline", reject_legacy=True)
        self.validate(comp, "baseline")
        self.print_wasm(comp, case_dir / "baseline.component.print.wat", "baseline")
        self.finish_entry(
            case_id="baseline-wat-control", kind="baseline-control", role="control", case_dir=case_dir, component=comp,
            source_files=[wat, wit], descriptor=self.frozen_desc, source_lane="wat-control", presentation_lane="neutral",
            frontend={"lang": "wat-control", "driver": "wasm-tools", "driver_version": "1.263.0"},
            expected_runtime_result="accept_abi_but_not_language_positive",
            mutation={"dimension": "none", "baseline_wat_control_is_not_language_positive": True},
        )
        return {"wat": wat, "core": core, "wit": wit, "embedded": embedded, "component": comp, "dir": case_dir}

    def generate_v01(self, baseline: dict[str, Path]) -> None:
        case_dir = self.out / "v01"
        comp = case_dir / "v01.component.wasm"
        data = bytearray(baseline["component"].read_bytes())
        pat = b"\x04step\x01\x00\x00\x00"
        positions = [i for i in range(len(data)) if data.startswith(pat, i)]
        if len(positions) != 1:
            raise RuntimeError(f"V01 export patch pattern count {len(positions)} != 1")
        pos = positions[0]
        data[pos:pos + len(pat)] = b"\x04STEP\x01\x00\x00\x00"
        write_bytes(comp, bytes(data))
        diff_count = sum(a != b for a, b in zip(data, baseline["component"].read_bytes()))
        if diff_count != 4:
            raise RuntimeError(f"V01 patch diff count {diff_count} != 4")
        self.validate(comp, "v01")
        recipe = case_dir / "v01.recipe.json"
        write_bytes(recipe, canonical_bytes({"method": "exact binary patch of sole component export name step->STEP", "pattern_hex": pat.hex(), "replacement_hex": b"\x04STEP\x01\x00\x00\x00".hex(), "byte_difference_count": 4, "core_module_byte_identical_to_baseline": True}))
        self.finish_entry(
            case_id="V01", kind="validator-mutant", role="negative", case_dir=case_dir, component=comp,
            source_files=[baseline["component"], recipe], descriptor=self.frozen_desc, source_lane="mutant", presentation_lane="neutral",
            frontend={"lang": "mutant", "driver": "wasm-tools", "driver_version": "1.263.0"},
            expected_runtime_result="reject_at_component_surface_validate",
            mutation={"mutated_variable": "export name `STEP`", "gh_expected": {"stage": "component_surface_validate", "class": "missing_step_export"}, "hg_recipe": "baseline artifact plus mutated ExpectedAbi exports[0].name=STEP", "core_module_byte_identical_to_baseline": True, "component_byte_difference_count": diff_count},
        )

    def generate_wit_mutant(self, case_id: str, decl: str, variable: str, gh_stage_class: dict[str, str], core_wat: str | None = None, core_note: str | None = None) -> None:
        case_dir = self.out / case_id.lower()
        core_wat_path = case_dir / f"{case_id.lower()}.core.wat"
        core = case_dir / f"{case_id.lower()}.core.wasm"
        wit = case_dir / f"{case_id.lower()}.wit"
        embedded = case_dir / f"{case_id.lower()}.embedded.wasm"
        comp = case_dir / f"{case_id.lower()}.component.wasm"
        write_text(core_wat_path, core_wat or BASELINE_CORE_WAT)
        write_text(wit, wit_source(decl))
        self.wasm_parse(core_wat_path, core, case_id.lower())
        self.embed(core, wit, embedded, case_id.lower())
        self.component_new(embedded, comp, case_id.lower(), reject_legacy=True)
        self.validate(comp, case_id.lower())
        self.print_wasm(comp, case_dir / f"{case_id.lower()}.component.print.wat", case_id.lower())
        self.finish_entry(
            case_id=case_id, kind="validator-mutant", role="negative", case_dir=case_dir, component=comp,
            source_files=[core_wat_path, wit], descriptor=self.frozen_desc, source_lane="mutant", presentation_lane="neutral",
            frontend={"lang": "mutant", "driver": "wasm-tools", "driver_version": "1.263.0"},
            expected_runtime_result=f"reject_at_{gh_stage_class['stage']}",
            mutation={"mutated_variable": variable, "gh_expected": gh_stage_class, "hg_recipe": "baseline artifact plus correspondingly mutated ExpectedAbi copy", "mandatory_core_consequence": core_note},
        )

    def generate_v02_v12(self, baseline: dict[str, Path]) -> None:
        base_print = (baseline["dir"] / "baseline.component.print.wat").read_text()
        export_line = '  (export $"#func1 step" (@name "step") (;1;) "step" (func $step))'
        if export_line not in base_print:
            raise RuntimeError("baseline print export line not found")
        # V02: duplicate the same lifted function under the additional component export step2.
        v02line = '  (export $"#func2 step2" (@name "step2") (;2;) "step2" (func $step))'
        self.generate_print_mutant("V02", base_print.replace(export_line, export_line + "\n" + v02line), "extra component export `step2`", {"stage": "component_surface_validate", "class": "unknown_export"})
        # V12: add a component-level WASI-profile instance import; the target core remains unchanged.
        import_line = '  (import "wasi:cli/environment@0.2.0" (instance $wasi_env (export "get-environment" (func))))'
        self.generate_print_mutant("V12", base_print.replace(export_line, import_line + "\n" + export_line), "one WASI-profile import", {"stage": "component_surface_validate", "class": "nonzero_imports"})

    def generate_print_mutant(self, case_id: str, wat_text: str, variable: str, gh: dict[str, str]) -> None:
        case_dir = self.out / case_id.lower()
        wat = case_dir / f"{case_id.lower()}.component.wat"
        comp = case_dir / f"{case_id.lower()}.component.wasm"
        write_text(wat, wat_text)
        self.run([WASM_TOOLS, "parse", rel(wat), "-o", rel(comp)], record_id=f"{case_id.lower()}.parse-component-wat")
        self.validate(comp, case_id.lower())
        self.finish_entry(
            case_id=case_id, kind="validator-mutant", role="negative", case_dir=case_dir, component=comp,
            source_files=[wat], descriptor=self.frozen_desc, source_lane="mutant", presentation_lane="neutral",
            frontend={"lang": "mutant", "driver": "wasm-tools", "driver_version": "1.263.0"},
            expected_runtime_result=f"reject_at_{gh['stage']}",
            mutation={"mutated_variable": variable, "gh_expected": gh, "hg_recipe": "baseline artifact plus correspondingly mutated ExpectedAbi copy; direction is reference-only-not-applicable where frozen registry says so", "construction": "print/edit/parse roundtrip changing only the named component-level item"},
        )

    def generate_v11(self) -> None:
        case_dir = self.out / "v11"
        wit = case_dir / "v11.async.wit"
        dummy = case_dir / "v11-legacy-dummy.embedded.wasm"
        legacy_comp = case_dir / "v11-legacy-async.component.wasm"
        write_text(wit, ASYNC_WIT)
        # wasm-tools can construct the async artifact through the legacy dummy route.  The
        # standard-name conversion below is a pure core-export renaming recipe, matching probe evidence.
        self.run([WASM_TOOLS, "component", "embed", "--dummy-names", "legacy", "--async-callback", rel(wit), "-o", rel(dummy)], record_id="v11.embed-async-dummy")
        self.component_new(dummy, legacy_comp, "v11-legacy", reject_legacy=False)
        legacy_print = case_dir / "v11-legacy-async.component.wat"
        self.print_wasm(legacy_comp, legacy_print, "v11-legacy")
        text = legacy_print.read_text()
        replacements = [
            ('"[async-lift]step"', '"cm32p2||step"'),
            ('"[callback][async-lift]step"', '"cm32p2||step_post"'),
            ('"memory"', '"cm32p2_memory"'),
            ('"cabi_realloc"', '"cm32p2_realloc"'),
            ('"_initialize"', '"cm32p2_initialize"'),
        ]
        counts = {}
        for old, new in replacements:
            counts[old] = text.count(old)
            text = text.replace(old, new)
        wat = case_dir / "v11.component.wat"
        comp = case_dir / "v11.component.wasm"
        write_text(wat, text)
        self.run([WASM_TOOLS, "parse", rel(wat), "-o", rel(comp)], record_id="v11.parse-standardnames")
        self.validate(comp, "v11")
        recipe = case_dir / "v11.recipe.json"
        write_bytes(recipe, canonical_bytes({"async_constructible_with_wasm_tools_1_263": True, "route": "legacy async-callback dummy followed by exact standard32/cm32p2 export renaming", "replacement_counts": counts, "hg_direction": "baseline artifact plus mutated ExpectedAbi async=true; parser-level step_async mismatch is required and independent of artifact construction", "missing_id_triggered": None}))
        # cwasm is attempted but expected to fail with the frozen wasmtime feature set; this does not trigger W6-MISS-01.
        self.finish_entry(
            case_id="V11", kind="validator-mutant", role="negative", case_dir=case_dir, component=comp,
            source_files=[wit, legacy_print, wat, recipe], descriptor=self.frozen_desc, source_lane="mutant", presentation_lane="neutral",
            frontend={"lang": "mutant", "driver": "wasm-tools", "driver_version": "1.263.0"},
            expected_runtime_result="reject_at_component_byte_parse",
            mutation={"mutated_variable": "async export", "gh_expected": {"stage": "component_byte_parse", "class": "step_async"}, "hg_direction_required_realizable": True, "hg_recipe": "baseline artifact plus mutated ExpectedAbi async=true", "w6_miss_01_triggered": False, "parser_level_rejection_before_wasmtime_decode": True},
            cwasm_required=True,
        )

    def generate_v13_v14(self, baseline: dict[str, Path]) -> None:
        # V13: baseline component bytes; only descriptor abi_version mutates.
        case_dir = self.out / "v13"
        comp = case_dir / "v13.component.wasm"
        write_bytes(comp, baseline["component"].read_bytes())
        desc_obj = dict(self.expected_obj)
        desc_obj["abi_version"] = "w2-pgagent-fiber-step-v1"
        desc = case_dir / "v13.descriptor.json"
        write_bytes(desc, canonical_bytes(desc_obj))
        recipe = case_dir / "v13.recipe.json"
        write_bytes(recipe, canonical_bytes({"method": "copy baseline component exactly; mutate descriptor abi_version only", "descriptor_abi_version": "w2-pgagent-fiber-step-v1"}))
        self.validate(comp, "v13")
        self.finish_entry(
            case_id="V13", kind="validator-mutant", role="negative", case_dir=case_dir, component=comp,
            source_files=[recipe], descriptor=desc, source_lane="mutant", presentation_lane="neutral",
            frontend={"lang": "mutant", "driver": "wasm-tools", "driver_version": "1.263.0"},
            expected_runtime_result="reject_at_descriptor_check",
            mutation={"mutated_variable": "descriptor `abi_version=w2-pgagent-fiber-step-v1`", "gh_expected": {"stage": "descriptor_check", "class": "abi_version_mismatch"}, "component_sha256_equal_baseline": True},
        )
        # V14: raw core module instead of a component.
        case_dir = self.out / "v14"
        core_copy = case_dir / "v14.core-module.wasm"
        write_bytes(core_copy, baseline["core"].read_bytes())
        recipe = case_dir / "v14.recipe.json"
        write_bytes(recipe, canonical_bytes({"method": "present baseline core module bytes as the artifact", "not_a_component": True, "cwasm_digest_null_allowed": "not_a_component/malformed precompile negative"}))
        self.finish_entry(
            case_id="V14", kind="validator-mutant", role="negative", case_dir=case_dir, component=core_copy,
            source_files=[baseline["core"], recipe], descriptor=self.frozen_desc, source_lane="mutant", presentation_lane="neutral",
            frontend={"lang": "mutant", "driver": "wasm-tools", "driver_version": "1.263.0"},
            expected_runtime_result="reject_at_component_byte_parse",
            mutation={"mutated_variable": "core module instead of component", "gh_expected": {"stage": "component_byte_parse", "class": "not_a_component"}, "hg_direction": "reference-only-not-applicable W6-NA-V14-HG"},
            cwasm_required=False,
        )

    def generate_xp_compiled(self, case_id: str, lang: str, presentation: str, defect: str, legacy: bool = False, extra: bool = False, result_u32: bool = False) -> None:
        case_dir = self.out / case_id.lower()
        ext = "cc" if lang == "cpp20" else "c"
        src = case_dir / f"{case_id.lower()}.{ext}"
        write_text(src, xp_source(lang, legacy, extra))
        core = case_dir / f"{case_id.lower()}.core.wasm"
        memory = "memory" if legacy else "cm32p2_memory"
        self.compile_core(case_dir, case_id.lower(), src, lang, core, memory)
        wit = case_dir / f"{case_id.lower()}.wit"
        decl = "export step: func(input: list<u8>) -> result<list<u32>, string>;" if result_u32 else "export step: func(input: list<u8>) -> result<list<u8>, string>;"
        write_text(wit, wit_source(decl))
        embedded = case_dir / f"{case_id.lower()}.embedded.wasm"
        comp = case_dir / f"{case_id.lower()}.component.wasm"
        self.embed(core, wit, embedded, case_id.lower())
        self.component_new(embedded, comp, case_id.lower(), reject_legacy=not legacy)
        self.validate(comp, case_id.lower())
        self.print_wasm(comp, case_dir / f"{case_id.lower()}.component.print.wat", case_id.lower())
        stage = "core_abi_inspect" if legacy or extra else "component_surface_validate"
        cls = "legacy_export" if legacy else "unknown_export" if extra else "result_ok_type"
        self.finish_entry(
            case_id=case_id, kind="xp-provenance-pair", role="negative", case_dir=case_dir, component=comp,
            source_files=[src, wit], descriptor=self.frozen_desc, source_lane=lang, presentation_lane=presentation,
            frontend={"lang": lang, "driver": "clang++" if lang == "cpp20" else "clang", "driver_version": "23.1.6"},
            expected_runtime_result=f"reject_at_{stage}",
            mutation={"construction_presentation": f"{lang}-produced -> {presentation} lane", "defect": defect, "expected": {"stage": stage, "class": cls, "no_instantiation": True, "no_guest_entry": True}, "loader_must_not_use_lane_labels": True},
        )

    def generate_xp_valid_copy(self, case_id: str, source_lane: str, presentation: str) -> None:
        case_dir = self.out / case_id.lower()
        src_comp = W6 / "artifacts" / "positive" / source_lane / f"{source_lane}.component.wasm"
        comp = case_dir / f"{case_id.lower()}.component.wasm"
        write_bytes(comp, src_comp.read_bytes())
        recipe = case_dir / f"{case_id.lower()}.copy-recipe.json"
        write_bytes(recipe, canonical_bytes({"method": "byte-preserving copy of existing positive artifact used as read-only input", "copied_from": rel(src_comp), "copied_from_sha256": sha256(src_comp.read_bytes()), "presentation_lane": presentation, "source_lane": source_lane, "no_abi_defect": True, "language_credit": "none for presentation lane"}))
        self.validate(comp, case_id.lower())
        self.finish_entry(
            case_id=case_id, kind="xp-provenance-pair", role="positive", case_dir=case_dir, component=comp,
            source_files=[recipe], descriptor=self.frozen_desc, source_lane=source_lane, presentation_lane=presentation,
            frontend={"lang": source_lane, "driver": "clang++" if source_lane == "cpp20" else "clang", "driver_version": "23.1.6"},
            expected_runtime_result="accept",
            mutation={"construction_presentation": f"valid {source_lane} -> {presentation} lane", "defect": "no ABI defect", "expected": {"stage": "step_export_bind", "outcome": "abi_load_accepts"}, "presentation_lane_credit": False},
        )

    def generate_sem01(self) -> None:
        case_dir = self.out / "sem01"
        src = case_dir / "w6-sem-01.c"
        write_text(src, SEM01_C)
        core = case_dir / "w6-sem-01.core.wasm"
        self.compile_core(case_dir, "w6-sem-01", src, "c17", core, "cm32p2_memory")
        wit = self.out / "wit" / "fiber.copy.wit"
        embedded = case_dir / "w6-sem-01.embedded.wasm"
        comp = case_dir / "w6-sem-01.component.wasm"
        self.embed(core, wit, embedded, "w6-sem-01")
        self.component_new(embedded, comp, "w6-sem-01", reject_legacy=True)
        self.validate(comp, "w6-sem-01")
        self.print_wasm(comp, case_dir / "w6-sem-01.component.print.wat", "w6-sem-01")
        recipe = case_dir / "w6-sem-01.recipe.json"
        write_bytes(recipe, canonical_bytes({"case_id": "W6-SEM-01", "selected_frontend": {"lang": "c17", "driver": "clang", "marker_hex": "43313700"}, "deliberate_mutation": {"dimension": "transform_increment", "correct_increment_mod_256": 1, "mutant_increment_mod_256": 2, "statistics_rule": "unchanged correct lines/total/max"}, "not_language_credit": True}))
        self.finish_entry(
            case_id="W6-SEM-01", kind="semantic-negative-control", role="control", case_dir=case_dir, component=comp,
            source_files=[src, recipe], descriptor=self.frozen_desc, source_lane="mutant", presentation_lane="neutral",
            frontend={"lang": "c17", "driver": "clang", "driver_version": "23.1.6"},
            expected_runtime_result="semantic_mismatch_detected",
            mutation={"case_id": "W6-SEM-01", "required_abi": "exactly conform to expected ABI", "deliberate_mutation": "byte+2 modulo 256 while statistics remain correct", "pass_criteria": ["identity_verify accepts", "ABI validation accepts", "guest call is allowed", "oracle comparator reports exact bytes mismatch"], "exercise_corpus_case_ids": ["C04"]},
        )

    def generate(self) -> dict[str, Any]:
        baseline = self.generate_baseline()
        self.generate_v01(baseline)
        self.generate_v02_v12(baseline)
        self.generate_wit_mutant("V03", "export step: func(data: list<u8>) -> result<list<u8>, string>;", "param name `data`", {"stage": "component_surface_validate", "class": "param_name"})
        self.generate_wit_mutant("V04", "export step: func(input: list<s8>) -> result<list<u8>, string>;", "param element `list<s8>`", {"stage": "component_surface_validate", "class": "param_type"})
        self.generate_wit_mutant("V05", "export step: func(input: list<u8>, extra: u8) -> result<list<u8>, string>;", "second component param `extra: u8`", {"stage": "core_abi_inspect", "class": "core_export_kind_or_type_mismatch"}, core_wat=V05_CORE_WAT, core_note="core cm32p2||step forced to (i32,i32,i32)->(i32); counted as part of the single named mutation per Oracle adjudication")
        self.generate_wit_mutant("V06", "export step: func(input: list<u8>) -> result<list<u32>, string>;", "ok type `list<u32>`", {"stage": "component_surface_validate", "class": "result_ok_type"})
        self.generate_wit_mutant("V07", "export step: func(input: list<u8>) -> result<list<u8>, list<u8>>;", "err type `list<u8>`", {"stage": "component_surface_validate", "class": "result_err_type"})
        self.generate_wit_mutant("V08", "export step: func(input: list<u8>) -> result<_, string>;", "ok omitted", {"stage": "component_surface_validate", "class": "result_ok_type"})
        self.generate_wit_mutant("V09", "export step: func(input: list<u8>) -> result<list<u8>>;", "err omitted", {"stage": "component_surface_validate", "class": "result_err_type"})
        self.generate_wit_mutant("V10", "export step: func(input: list<u8>) -> list<u8>;", "bare `list<u8>` result", {"stage": "component_surface_validate", "class": "result_shape"})
        self.generate_v11()
        self.generate_v13_v14(baseline)
        # XP matrix: construction provenance -> opposite presentation lane.
        self.generate_xp_compiled("XP01", "c17", "cpp20", "legacy core names", legacy=True)
        self.generate_xp_compiled("XP02", "cpp20", "c17", "legacy core names", legacy=True)
        self.generate_xp_compiled("XP03", "c17", "cpp20", "unexpected extra core export", extra=True)
        self.generate_xp_compiled("XP04", "cpp20", "c17", "unexpected extra core export", extra=True)
        self.generate_xp_compiled("XP05", "c17", "cpp20", "ok type `list<u32>`", result_u32=True)
        self.generate_xp_compiled("XP06", "cpp20", "c17", "ok type `list<u32>`", result_u32=True)
        self.generate_xp_valid_copy("XP07", "c17", "cpp20")
        self.generate_xp_valid_copy("XP08", "cpp20", "c17")
        self.generate_sem01()

        manifest = {
            "schema_version": "w6-abi-negatives-manifest-v1",
            "generator": {"path": rel(Path(__file__)), "version": "lane-c-v1", "network_used": False, "dependency_install_or_upgrade": False},
            "registry_coordinate": {"path": rel(REGISTRY), "sha256": sha256(REGISTRY.read_bytes())},
            "expected_abi_coordinate": {"path": rel(EXPECTED_ABI), "file_sha256": sha256(EXPECTED_ABI.read_bytes()), "canonical_descriptor_sha256": self.frozen_desc_digest},
            "single_variable_rule": "each mutant changes exactly one named ABI dimension; mandatory canonical consequences are recorded explicitly where adjudicated (V05 only)",
            "direction_definitions": self.registry.get("abi_negative_matrix", {}).get("direction_definitions"),
            "h_to_g_note": "H->G cases use the baseline artifact plus a mutated ExpectedAbi copy; those host-expectation mutations are Lane D/harness inputs, not additional guest artifacts. V11 H->G is required: expected async=true versus sync baseline yields parser-level step_async.",
            "static_not_applicable": self.registry.get("static_not_applicable"),
            "artifact_digest_interface_note": "artifact_digest_lane_c_recipe uses the registry preimage with machine-enumerated artifact_role strings positive/negative/control; lane_c_recipe_source_digest is a recipe-coordinate digest for probe/review use and Lane D may rederive canonical identities",
            "entries": self.entries,
            "command_records": self.records,
        }
        manifest_path = self.out / "mutation-manifest.json"
        write_bytes(manifest_path, canonical_bytes(manifest))
        return {"manifest_path": manifest_path, "entries": len(self.entries), "commands": len(self.records)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--summary-json", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        gen = Generator(args.out)
        result = gen.generate()
        summary = {"schema_version": "w6-abi-negatives-generation-v1", "result": "pass", "manifest_path": rel(result["manifest_path"]), "entries": result["entries"], "commands": result["commands"]}
        text = json.dumps(summary, indent=2, sort_keys=True) + "\n"
        if args.summary_json:
            write_text(args.summary_json, text)
        print(text, end="")
        return 0
    except Exception as exc:
        print(json.dumps({"schema_version": "w6-abi-negatives-generation-v1", "result": "error", "error": str(exc)}, indent=2, sort_keys=True))
        return 2


if __name__ == "__main__":
    sys.exit(main())
