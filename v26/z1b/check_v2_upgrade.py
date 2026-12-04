#!/usr/bin/env python3
"""v26-Z1b contract v2 upgrade checks (Z2 envelope/output_hash slice).

Static machine checks for v26/contracts/schema/logical-schemas-v2.md plus real
scratch-PostgreSQL validation of v26/contracts/schema/0002_pgagent_wasm_catalog.sql:

1. v0/v1 snapshot integrity: recompute their composite digests and require the
   historically recorded values. v0/v1 gates remain independent and must also
   be run; this script does not replace them.
2. Carry-forward fidelity: budget context, capability context, typed_error,
   and the Z4 wall_clock enforcement block must be deep-equal between v1 and
   v2 modulo version strings. The field inventory must be identical except for
   exactly one inserted step_receipt.output_commitment_contract column.
3. Line-level carry-forward: every v1 line must survive in v2 except the exact
   approved retirement multiset below. This makes silent prose drift fail closed.
4. Z2 semantics: envelope, output-hash schema, and output-commitment bundle
   machine blocks must exactly match the adjudicated contract direction.
5. DDL validation: because v2 intentionally changes receipt shape, install the
   standalone 0002 DDL twice in disposable locked PostgreSQL, compare physical
   shape with the independent inventory, insert a positive trust-chain receipt
   using the new bundle column, and verify missing/invalid/unknown bundle values
   plus the inherited negative cases fail by the expected constraints.

Run from repository root:

    uv run --frozen python v26/z1b/check_v2_upgrade.py

Exit code 0 and final stdout line `RESULT PASS` means pass.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import tomllib
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
V0_LOGICAL_PATH = ROOT / "v26/contracts/schema/logical-schemas-v0.md"
V1_LOGICAL_PATH = ROOT / "v26/contracts/schema/logical-schemas-v1.md"
V2_LOGICAL_PATH = ROOT / "v26/contracts/schema/logical-schemas-v2.md"
V1_DDL_PATH = ROOT / "v26/contracts/schema/0001_pgagent_wasm_catalog.sql"
V2_DDL_PATH = ROOT / "v26/contracts/schema/0002_pgagent_wasm_catalog.sql"
DECISION_PATH = ROOT / "v26/designs/envelope-format-decision-v1.md"
SIGNOFF_PATH = ROOT / "v26/designs/envelope-format-decision-v1-owner-signoff-2026-12-05.md"
LOCK_PATH = ROOT / "v26/toolchain-lock.toml"
DB_NAME = "z1b_contract_v2_check"
QUERY_LOG_CAP = 256

V0_COMPOSITE_DIGEST_PINNED = "89f3582e3811aca2bbbaec791d9e6846e2d455de873158d683a6bc2690176cb2"
V1_COMPOSITE_DIGEST_PINNED = "50d6e868148a765dfbe10073414c75650f714b4c328802daba03ffbb67adc8c6"

V0_DIGEST_INPUTS = [
    "v26/contracts/schema/0001_pgagent_wasm_catalog.sql",
    "v26/contracts/schema/logical-schemas-v0.md",
    "v26/z1b/run_checks.py",
    "v26/z1b/README.md",
    "v26/toolchain-lock.toml",
]

V1_DIGEST_INPUTS = [
    "v26/contracts/schema/0001_pgagent_wasm_catalog.sql",
    "v26/contracts/schema/logical-schemas-v1.md",
    "v26/z1b/check_v1_upgrade.py",
    "v26/toolchain-lock.toml",
]

V2_DIGEST_INPUTS = [
    "v26/contracts/schema/0002_pgagent_wasm_catalog.sql",
    "v26/contracts/schema/logical-schemas-v2.md",
    "v26/z1b/check_v2_upgrade.py",
    "v26/designs/envelope-format-decision-v1.md",
    "v26/designs/envelope-format-decision-v1-owner-signoff-2026-12-05.md",
    "v26/toolchain-lock.toml",
]

CARRIED_BLOCK_MARKERS = [
    "json-z1b-budget-context",
    "json-z1b-capability-context",
    "json-z1b-typed-error",
    "json-z1b-wall-clock-enforcement",
]

RECEIPT_FIELDS_V1 = [
    "artifact_digest",
    "source_digest",
    "cwasm_digest",
    "engine_fingerprint",
    "compiler_options_digest",
    "approval_id",
    "build_attestation_id",
    "abi_version",
    "execution_id",
    "attempt",
    "input_hash",
    "output_hash",
    "fuel_consumed",
    "budget_usage",
]

BUNDLE_COLUMN = "output_commitment_contract"
BUNDLE_VALUE = "pgagent-output-commitment-cbor-v1"
RECEIPT_FIELDS_V2 = [
    "artifact_digest",
    "source_digest",
    "cwasm_digest",
    "engine_fingerprint",
    "compiler_options_digest",
    "approval_id",
    "build_attestation_id",
    "abi_version",
    "execution_id",
    "attempt",
    "input_hash",
    "output_hash",
    "output_commitment_contract",
    "fuel_consumed",
    "budget_usage",
]

BUDGET_FIELDS = [
    "wall_clock_deadline",
    "fuel_limit",
    "guest_memory_limit",
    "table_limit",
    "host_sql_time_limit",
    "host_sql_row_limit",
    "host_sql_bytes_limit",
    "input_bytes_limit",
    "output_bytes_limit",
    "compile_time_limit",
    "instantiation_time_limit",
    "serialization_bytes_limit",
    "max_nesting_depth",
]

TYPED_ERROR_VALUES = [
    "budget_exhausted",
    "guest_trap",
    "business_error",
    "host_sql_error",
    "load_rejected",
    "authorization_denied",
    "capacity_denied",
]

EXPECTED_TABLES = [
    "artifact",
    "artifact_build",
    "artifact_approval",
    "artifact_build_attestation",
    "step_receipt",
    "step_receipt_query_log",
]

COMPOSITION_WORDS = ("fiber", "episode", "pin", "inverse")
ALLOWED_RECEIPT_FK_TABLES = {
    "artifact",
    "artifact_build",
    "artifact_approval",
    "artifact_build_attestation",
}

EXPECTED_ENVELOPE: dict[str, Any] = {
    "version": "v2-draft",
    "physical_encoding": "pgagent-envelope-cbor-v1",
    "envelope_schema": "pgagent-envelope-schema-v1",
    "canonicalization_source": "v26/designs/envelope-format-decision-v1.md",
    "canonicalization_sections": ["4", "5"],
    "contract_direction_only": True,
    "spike_harness_approved_as_production_codec": False,
    "root_fields_closed": True,
    "unknown_root_keys": "reject",
    "in_band_versioned_wrapper": False,
    "required_logical_fields": [
        {"name": "step_index", "type": "uint32", "required": True},
        {
            "name": "input_ref",
            "type": "object",
            "required": True,
            "fields_closed": True,
            "required_fields_exactly": ["kind", "locator"],
            "unknown_keys": "reject",
            "kind_type": "text_closed_enum",
            "kind_enum": ["feed", "pg_reified", "cad_generation"],
            "locator_type": "opaque_bytes",
            "locator_required": True,
            "locator_nonempty": True,
            "locator_nonempty_for_kinds": ["feed", "pg_reified", "cad_generation"],
        },
        {
            "name": "generation",
            "type": "uint64|null",
            "required": True,
            "null_meaning": "host_originated_feed_without_pg_or_cad_generation",
        },
        {"name": "content_hash", "type": "sha256_hex", "required": True},
        {"name": "manifest_digest", "type": "sha256_hex|null", "required": True, "nonnull_condition": "wide_derived_scan_input"},
        {
            "name": "outcome",
            "type": "oneof",
            "required": True,
            "variants": ["result", "next", "done"],
            "exactly_one_variant": True,
            "payload_type": "opaque_bytes",
        },
    ],
    "payload_semantics": "opaque_bytes_at_mechanism_layer_no_inline_vs_reference_distinction",
    "typed_error_is_envelope_root_field": False,
    "typed_error_is_outcome_variant": False,
    "fixture_local_exceptions_not_production": [
        "missing_locator",
        "empty_locator",
        "fixture_local_locator_spelling",
        "fixture_local_payload_shapes",
    ],
    "production_vectors_status": "c6_obligation_not_completed_here",
    "generation_null_allowed_only_when_input_ref_kind": "feed",
}

EXPECTED_OUTPUT_HASH_SCHEMA: dict[str, Any] = {
    "version": "v2-draft",
    "schema_id": "pgagent-output-hash-schema-v1",
    "physical_profile": "pgagent-envelope-cbor-v1",
    "envelope_schema": "pgagent-envelope-schema-v1",
    "preimage": {
        "type": "canonical_cbor_array",
        "outer_array_length": 3,
        "elements": ["pgagent-envelope-cbor-v1", "pgagent-output-hash-schema-v1", ["branch", "body"]],
        "inner_array_length": 2,
        "branch_type": "uint",
        "body_embedding": "embedded_cbor_data_item_not_byte_string_wrapping",
        "canonicalization_profile": "pgagent-envelope-cbor-v1",
    },
    "hash_algorithm": "SHA-256",
    "hash_input": "complete_canonical_cbor_preimage_bytes",
    "digest_encoding": "lowercase_hex_text",
    "digest_length_chars": 64,
    "excluded_envelope_input_fields": ["step_index", "input_ref", "generation", "content_hash", "manifest_digest"],
    "branch_closed": True,
    "branches": [
        {
            "branch": 0,
            "name": "outcome",
            "body_type": "cbor_map",
            "exactly_one_key_of": ["result", "next", "done"],
            "unknown_keys": "reject",
            "payload_type": "opaque_bytes",
            "payload_required": True,
            "payload_semantics": "opaque_at_mechanism_layer_composition_contract_above",
        },
        {
            "branch": 1,
            "name": "typed_error",
            "body_type": "cbor_map",
            "required_keys_exactly": ["code", "detail"],
            "unknown_keys": "reject",
            "code_type": "text_closed_enum",
            "code_enum": TYPED_ERROR_VALUES,
            "detail_type": "opaque_bytes",
            "detail_required": True,
            "detail_zero_length_allowed": True,
            "diagnostic_structure": "outside_mechanism_contract",
        },
    ],
    "production_vectors_status": "c6_obligation_not_completed_here",
}

EXPECTED_COMMITMENT_CONTRACT: dict[str, Any] = {
    "version": "v2-draft",
    "column_name": "output_commitment_contract",
    "column_type": "text",
    "not_null": True,
    "closed_enum": True,
    "enum_values": ["pgagent-output-commitment-cbor-v1"],
    "immutable_expansions": {
        "pgagent-output-commitment-cbor-v1": {
            "physical_profile": "pgagent-envelope-cbor-v1",
            "envelope_schema": "pgagent-envelope-schema-v1",
            "output_hash_schema": "pgagent-output-hash-schema-v1",
            "hash_algorithm": "SHA-256",
            "digest_encoding": "lowercase_hex_text",
            "digest_length_chars": 64,
        }
    },
    "receipt_only_audit_metadata": True,
    "cryptographic_proof_by_itself": False,
    "self_verifying_against_output_bytes": False,
    "required_because_receipt_does_not_store_output_bytes": True,
    "artifact_digest_is_output_hash_policy_authority": False,
    "descriptor_is_output_hash_policy_authority": False,
    "descriptor_may_declare_artifact_visible_wire_compatibility": "future_c1_closed_schema_binding_only",
    "in_band_versioned_wrapper": False,
    "host_write_source": "same_settlement_context_as_output_hash",
    "unknown_values": "reject",
    "missing_values": "reject",
}

# Exact line-multiset of v1 lines retired (replaced) in v2. Every other v1
# line must survive in v2 with at least its v1 multiplicity. New v2 lines are
# additions; silent deletion or editing of inherited prose fails here.
V1_LINES_RETIRED_IN_V2: list[tuple[str, int]] = [
    ('# v26 pgagent_wasm 核心 schema 逻辑合同 `logical-schemas-v1`', 1),
    ('日期：2026-12-05 · 版本签章：**v1-draft**（草案，不是冻结；下游引用按 roadmap §9.3 自动继承草案地位） · 适用计划：`docs/plans/v26-z1b-core-schema-contract-plan-2026-12-03.md` · 物理 DDL：`v26/contracts/schema/0001_pgagent_wasm_catalog.sql` · 地位：机制层最小数据面合同；不定义 fiber/episode/pin 等组合面 schema。', 1),
    ('- **变更原因**：Z4 epoch spike 裁决文档 `v26/designs/epoch-interrupt-decision-v1.md`（含 2026-12-05 owner resolution addendum）落入合同。', 1),
    ('- **升版范围**：**仅限 §4 `wall_clock_deadline` 的强制强度语义**（新增 §4.1）。数据形状、必填性、meet 代数、typed_error 闭枚举、capability/envelope 逻辑形状、receipt/catalog 全部条款、具名偏差登记与物理 DDL 均未变更。', 1),
    ('- **工件形态裁决**：采用全量版本化快照而非增补件/补丁件，理由：(a) 本文的机器可读字段清单必须是单一文档自包含的独立权威（见上引文），增补件会把合同权威拆到多个文档；(b) roadmap §9.2/§9.3 要求下游按新版本号引用合同，全量快照给出无歧义的版本身份；(c) 仓内既有归口先例（Z5 冻结快照、本 v0 快照）均为全量版本化工件，引入 addendum+registry 机制属于发明新归口纪律。继承内容的逐块机检等价性由 `v26/z1b/check_v1_upgrade.py` 强制，消除复制漂移风险。', 1),
    ('- **继承规则**：v0-draft 的全部裁决由本 v1 原样继承并继续构成合同内容；正文中「v0-draft」字样（如「Z1b v0-draft 裁决」「具名偏差登记（v0-draft）」「本 v0-draft」）是对裁决出处的事实指称，不表示本 v1 重新裁决这些条款，也不表示这些条款停留在 v0 而未被继承。', 1),
    ('- **明确非授权/非变更**：本升版不是生产启用批准；不批准 probe-local SQLSTATE `53000` 进入生产合同；不开放 nested/reentry 或 in-backend threaded worker fibers；不包含 Z2 envelope 物理编码裁决（`physical_encoding` 仍为 `pending_z2_decision`）；不修改任何 DDL 物理形状；不解除裁决文档 §0.1 所列任何补证 gate。', 1),
    ('本草案的 digest 输入全集**恰好**是以下四项的 canonical UTF-8/LF 字节流：', 1),
    ('1. `v26/contracts/schema/0001_pgagent_wasm_catalog.sql`', 1),
    ('2. `v26/contracts/schema/logical-schemas-v1.md`', 1),
    ('3. `v26/z1b/check_v1_upgrade.py`', 1),
    ('4. `v26/toolchain-lock.toml`', 1),
    ('digest 算法：逐项计算文件字节的 SHA-256，再按上表顺序把 `相对路径 + NUL + 文件 digest 二进制 + LF` 输入复合 SHA-256。`v26/z1b/check_v1_upgrade.py` 每次实跑时重新计算并打印该草案 digest；因为输入包含本文自身，digest 不内嵌回本文，避免自引用伪冻结。任何后续裁决（包括 Z2 envelope 物理编码）落入合同时，必须按 roadmap §9 走合同升版 PR，不得原地改写本 `v1-draft` 快照，也不得原地改写 v0-draft 快照。', 1),
    ('`step_receipt` 严格采用 pgwasm §8 字段全集，不增加 fiber/episode/pin 等组合字段：', 1),
    ('`(artifact_digest, source_digest, cwasm_digest, engine_fingerprint, compiler_options_digest, approval_id, build_attestation_id, abi_version, execution_id, attempt, input_hash, output_hash, fuel_consumed, budget_usage)`，主键 `(execution_id, attempt)`。', 1),
    ('`input_hash` 的跨 attempt 幂等身份语义引用 Z5 TB4.3/TB4.4：至少覆盖操作、目标身份、影响语义参数、制品/contract digest 与适用 generation/pin 身份；本合同不重复裁决。`output_hash` 是对该 attempt 的 canonical outcome 字节或 canonical typed error 字节的承诺；它不是成功标志。其精确字节编码受 Z2 envelope 物理编码裁决与后续合同升版约束。`budget_usage` 在本层只约束为 JSON object 且其 SQL 文本表示不超过 1024 字节；usage key 的封闭清单与计量语义归 C4 预算实施合同，Z1b 不发明。', 1),
    ('  "version": "v1-draft",', 6),
    ('## 7. envelope/outcome 逻辑形状', 1),
    ('envelope/outcome 的内部物理编码不在本合同裁决：CBOR/canonical JSON/混合由 Z2 裁决，裁决后按 roadmap §9 落入本合同升版。v0-draft 只定义格式中立的必填逻辑字段；unknown key 的封闭性与 canonical 字节规则待 Z2/升版。', 1),
    ('| `input_ref` | object | 是 | 输入引用：`kind ∈ {feed, pg_reified, cad_generation}` 加 opaque locator；不是裸 SQL 或文件路径授权 |', 1),
    ('| `outcome` | oneof | 是 | `{result: bytes-or-reference}` 或 `{next: opaque continuation}` 或 `{done: terminal summary}` 三者恰一 |', 1),
    ('  "physical_encoding": "pending_z2_decision",', 1),
    ('    {"name":"input_ref","type":"object","required":true,"kind_enum":["feed","pg_reified","cad_generation"]},', 1),
    ('    {"name":"outcome","type":"oneof","required":true,"variants":["result","next","done"]}', 1),
]

V2_REQUIRED_SENTINELS = [
    "**v2-draft**",
    "pgagent-envelope-cbor-v1",
    "pgagent-envelope-schema-v1",
    "pgagent-output-hash-schema-v1",
    "pgagent-output-commitment-cbor-v1",
    "不是把 Z2 spike harness 批准为 production codec",
    "没有 in-band versioned wrapper",
    "production envelope vectors 与 independent output_hash vectors 仍是 C6 义务",
    "恰好 `kind + locator` 两个 key",
    "locator` 对所有 production kinds（包括 `feed`）均为非空 opaque bytes",
    "`generation=null` 的规则与 locator 非空规则正交",
    "receipt 不持久化 output bytes",
    "不是 cryptographic proof by itself",
    "Oracle lanes 最初并不一致",
    "prompt-exports/oracle-chat-2026-12-05-022410-new-chat-6616a4-4509.md",
    "prompt-exports/oracle-chat-2026-12-05-025404-new-chat-6616a4-384a.md",
    "body` 是作为 CBOR data item 直接嵌入内层 array 的 map",
    "`output_hash` 排除全部 envelope input fields",
    "coarse、nondeterministic、best-effort epoch interruption",
    "cancel precedence 必须高于 budget classification",
    "**禁止 ceil**",
    V0_COMPOSITE_DIGEST_PINNED,
    V1_COMPOSITE_DIGEST_PINNED,
]

V2_FORBIDDEN_SENTINELS = [
    "pending_z2_decision",
    "CBOR/canonical JSON/混合由 Z2 裁决",
    "格式中立的必填逻辑字段",
]


class CheckFailure(RuntimeError):
    pass


def compact(text: str, limit: int = 400) -> str:
    value = " ".join(text.strip().split())
    if len(value) > limit:
        return value[: limit - 1] + "…"
    return value


def require(condition: bool, message: str) -> None:
    if not condition:
        raise CheckFailure(message)


def extract_json_block(text: str, marker: str) -> dict[str, Any]:
    pattern = rf"```{re.escape(marker)}\n(.*?)\n```"
    matches = re.findall(pattern, text, flags=re.S)
    require(len(matches) == 1, f"{marker}: expected exactly one machine block, found {len(matches)}")
    try:
        value = json.loads(matches[0])
    except json.JSONDecodeError as exc:
        raise CheckFailure(f"{marker}: invalid JSON: {exc}") from exc
    require(isinstance(value, dict), f"{marker}: top-level JSON must be an object")
    return value


def extract_table_block(sql_text: str, table_name: str) -> str:
    marker = f"CREATE TABLE IF NOT EXISTS pgagent_wasm.{table_name} ("
    start = sql_text.find(marker)
    require(start >= 0, f"DDL missing create-table block for {table_name}")
    end = sql_text.find("\n);\n", start)
    require(end >= 0, f"DDL create-table block for {table_name} is not terminated")
    return sql_text[start:end + len("\n);\n")]


def composite_digest(inputs: list[str]) -> str:
    composite = hashlib.sha256()
    for rel in inputs:
        path = ROOT / rel
        require(path.is_file(), f"digest input missing: {rel}")
        data = path.read_bytes()
        require(b"\r" not in data, f"{rel}: digest input is not LF-only")
        file_digest = hashlib.sha256(data).digest()
        composite.update(rel.encode("utf-8"))
        composite.update(b"\0")
        composite.update(file_digest)
        composite.update(b"\n")
    return composite.hexdigest()


def without_version(block: dict[str, Any]) -> dict[str, Any]:
    copy = dict(block)
    copy.pop("version", None)
    return copy


def scrub_pg_env() -> dict[str, str]:
    env = os.environ.copy()
    return {key: value for key, value in env.items() if not key.startswith("PG")}


def run(argv: list[str], *, input_text: str | None = None, timeout: int = 30) -> dict[str, Any]:
    try:
        done = subprocess.run(
            argv,
            input=input_text,
            text=True,
            capture_output=True,
            timeout=timeout,
            env=scrub_pg_env(),
            check=False,
        )
        return {
            "exit": done.returncode,
            "stdout": done.stdout,
            "stderr": done.stderr,
            "text": done.stdout + done.stderr,
        }
    except FileNotFoundError as exc:
        return {"exit": 127, "stdout": "", "stderr": str(exc), "text": str(exc)}
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout if isinstance(exc.stdout, str) else ""
        err = exc.stderr if isinstance(exc.stderr, str) else ""
        return {"exit": 124, "stdout": out, "stderr": err, "text": out + err}


def check_snapshot_integrity() -> None:
    actual_v0 = composite_digest(V0_DIGEST_INPUTS)
    require(
        actual_v0 == V0_COMPOSITE_DIGEST_PINNED,
        "v0 snapshot composite digest drifted: "
        f"expected {V0_COMPOSITE_DIGEST_PINNED}, got {actual_v0}. "
        "A v0 digest input mutated; the v0 snapshot must remain historically intact.",
    )
    actual_v1 = composite_digest(V1_DIGEST_INPUTS)
    require(
        actual_v1 == V1_COMPOSITE_DIGEST_PINNED,
        "v1 snapshot composite digest drifted: "
        f"expected {V1_COMPOSITE_DIGEST_PINNED}, got {actual_v1}. "
        "A v1 digest input (0001 DDL, logical-schemas-v1.md, check_v1_upgrade.py, "
        "toolchain-lock.toml) mutated; the v1 snapshot must remain historically intact.",
    )


def check_digest_input_listing(v2_text: str) -> None:
    require("### digest 输入全集" in v2_text, "v2 missing digest input section")
    section = v2_text.split("### digest 输入全集", 1)[1].split("## 1.", 1)[0]
    entries = re.findall(r"^\d+\. `([^`]+)`", section, flags=re.M)
    require(entries == V2_DIGEST_INPUTS, f"v2 digest input list mismatch: {entries!r}")


def check_carry_forward(v1_text: str, v2_text: str) -> dict[str, dict[str, Any]]:
    blocks: dict[str, dict[str, Any]] = {}
    for marker in CARRIED_BLOCK_MARKERS:
        v1_block = extract_json_block(v1_text, marker)
        v2_block = extract_json_block(v2_text, marker)
        require(v1_block.get("version") == "v1-draft", f"{marker}: v1 block version is not v1-draft")
        require(v2_block.get("version") == "v2-draft", f"{marker}: v2 block version is not v2-draft")
        require(
            without_version(v1_block) == without_version(v2_block),
            f"{marker}: carried-forward content diverged between v1 and v2 (modulo version string)",
        )
        blocks[marker] = v2_block

    budget = blocks["json-z1b-budget-context"]
    require(budget.get("field_count") == 13, "v2 budget_context field_count must remain 13")
    names = [field["name"] for field in budget.get("fields", [])]
    require(names == BUDGET_FIELDS, f"v2 budget_context field list/order drifted: {names!r}")
    require(all(field.get("required") is True for field in budget["fields"]), "v2 budget fields must all remain required")
    require(budget["fields"][0].get("meet") == "earlier", "v2 wall_clock_deadline meet must remain earlier")
    require(all(field.get("meet") == "min" for field in budget["fields"][1:]), "v2 numeric budget fields must keep min meet")
    require(budget["fields"][0].get("type") == "timestamptz", "v2 wall_clock_deadline type must remain timestamptz")

    typed_error = blocks["json-z1b-typed-error"]
    typed_values = [item.get("value", "") for item in typed_error.get("enum_values", [])]
    require(typed_values == TYPED_ERROR_VALUES, f"v2 typed_error enum drifted: {typed_values!r}")
    require(len(typed_values) == 7 and len(set(typed_values)) == 7, "v2 typed_error enum must remain exactly seven unique values")
    forbidden = [value for value in typed_values if re.search(r"cancel|fatal|abort", value, flags=re.I)]
    require(not forbidden, f"v2 typed_error enum contains forbidden cancel/fatal/abort values: {forbidden!r}")

    enforcement = blocks["json-z1b-wall-clock-enforcement"]
    require(enforcement.get("hard_wall_clock_guarantee") is False, "Z4 hard-wall-clock negative guarantee drifted")
    require(enforcement.get("fuel_mandatory") is True and enforcement.get("epoch_replaces_fuel") is False, "Z4 fuel-mandatory semantics drifted")
    require(enforcement.get("cancel_precedence_over_budget_classification") is True, "Z4 cancel precedence drifted")
    require(enforcement.get("production_enablement_approved") is False, "Z4 production enablement must remain unapproved")

    inv1 = extract_json_block(v1_text, "json-z1b-field-inventory")
    inv2 = extract_json_block(v2_text, "json-z1b-field-inventory")
    require(inv1.get("version") == "v1-draft", "field inventory: v1 block version is not v1-draft")
    require(inv2.get("version") == "v2-draft", "field inventory: v2 block version is not v2-draft")
    for key in ["schema", "core_tables", "auxiliary_tables"]:
        require(inv1.get(key) == inv2.get(key), f"field inventory top-level {key} drifted")
    tables1 = {table["name"]: table for table in inv1.get("tables", []) if isinstance(table, dict)}
    tables2 = {table["name"]: table for table in inv2.get("tables", []) if isinstance(table, dict)}
    require(set(tables1) == set(tables2) == set(EXPECTED_TABLES), "field inventory table set drifted")
    for table_name in sorted(set(tables1) - {"step_receipt"}):
        require(tables1[table_name] == tables2[table_name], f"inventory table {table_name} changed outside approved receipt slice")
    receipt1 = tables1["step_receipt"]
    receipt2 = tables2["step_receipt"]
    require(receipt1["primary_key"] == receipt2["primary_key"] == ["execution_id", "attempt"], "receipt primary key drifted")
    cols1 = receipt1["columns"]
    cols2 = receipt2["columns"]
    require([col["name"] for col in cols1] == RECEIPT_FIELDS_V1, "v1 receipt inventory no longer matches historical field order")
    require([col["name"] for col in cols2] == RECEIPT_FIELDS_V2, "v2 receipt inventory does not insert exactly one bundle column after output_hash")
    require([col for col in cols2 if col["name"] != BUNDLE_COLUMN] == cols1, "receipt inventory changed beyond insertion of output_commitment_contract")
    inserted = [col for col in cols2 if col["name"] == BUNDLE_COLUMN]
    require(inserted == [{"name": BUNDLE_COLUMN, "type": "text", "not_null": True}], "inserted bundle column inventory shape mismatch")
    blocks["json-z1b-field-inventory"] = inv2

    env1 = extract_json_block(v1_text, "json-z1b-envelope-outcome")
    env2 = extract_json_block(v2_text, "json-z1b-envelope-outcome")
    require(env1.get("version") == "v1-draft", "v1 envelope block version drifted")
    require(env1.get("physical_encoding") == "pending_z2_decision", "v1 envelope historical pending-Z2 state drifted")
    require(env2.get("version") == "v2-draft", "v2 envelope block version is not v2-draft")
    blocks["json-z1b-envelope-outcome"] = env2
    return blocks


def check_line_level_carry_forward(v1_text: str, v2_text: str) -> None:
    missing = Counter(v1_text.splitlines()) - Counter(v2_text.splitlines())
    expected = Counter(dict(V1_LINES_RETIRED_IN_V2))
    require(
        missing == expected,
        "line-level carry-forward violation: v1 lines retired in v2 differ from the approved upgrade set.\n"
        f"unexpected_retired={dict(missing - expected)!r}\n"
        f"approved_but_present={dict(expected - missing)!r}\n"
        "Inherited v1 prose must not be edited in place; contract changes require a new version.",
    )


def exact_block_check(label: str, actual: dict[str, Any], expected: dict[str, Any]) -> None:
    require(
        actual == expected,
        f"{label} diverged from approved Z2 semantic marker set:\n"
        f"expected={json.dumps(expected, sort_keys=True, ensure_ascii=False)}\n"
        f"actual={json.dumps(actual, sort_keys=True, ensure_ascii=False)}",
    )


def check_z2_machine_blocks(v2_text: str, carried_blocks: dict[str, dict[str, Any]]) -> None:
    envelope = extract_json_block(v2_text, "json-z1b-envelope-outcome")
    output_hash = extract_json_block(v2_text, "json-z1b-output-hash-schema")
    commitment = extract_json_block(v2_text, "json-z1b-output-commitment-contract")
    exact_block_check("envelope machine block", envelope, EXPECTED_ENVELOPE)
    exact_block_check("output-hash machine block", output_hash, EXPECTED_OUTPUT_HASH_SCHEMA)
    exact_block_check("output-commitment machine block", commitment, EXPECTED_COMMITMENT_CONTRACT)

    typed_values = [item["value"] for item in carried_blocks["json-z1b-typed-error"]["enum_values"]]
    typed_branch = output_hash["branches"][1]
    require(typed_branch["code_enum"] == typed_values, "typed_error output-hash code enum must exactly reuse the unchanged §6 closed enum")

    root_names = [field["name"] for field in envelope["required_logical_fields"]]
    require(root_names == ["step_index", "input_ref", "generation", "content_hash", "manifest_digest", "outcome"], "production envelope root field set/order must remain exactly the six existing fields")
    require(output_hash["excluded_envelope_input_fields"] == root_names[:-1], "output_hash must exclude exactly the five envelope input-side root fields")

    expansion = commitment["immutable_expansions"][BUNDLE_VALUE]
    require(expansion["physical_profile"] == envelope["physical_encoding"], "bundle physical profile inconsistent with envelope block")
    require(expansion["envelope_schema"] == envelope["envelope_schema"], "bundle envelope schema inconsistent with envelope block")
    require(expansion["output_hash_schema"] == output_hash["schema_id"], "bundle output hash schema inconsistent with output-hash block")
    require(expansion["digest_encoding"] == output_hash["digest_encoding"], "bundle digest encoding inconsistent with output-hash block")
    require(expansion["digest_length_chars"] == output_hash["digest_length_chars"], "bundle digest length inconsistent with output-hash block")
    require(commitment["in_band_versioned_wrapper"] is False and envelope["in_band_versioned_wrapper"] is False, "v2 must not introduce an in-band versioned wrapper")
    require(commitment["artifact_digest_is_output_hash_policy_authority"] is False, "artifact_digest must not become output-hash policy authority")
    require(commitment["descriptor_is_output_hash_policy_authority"] is False, "descriptor must not become output-hash policy authority")
    require(output_hash["preimage"]["body_embedding"] == "embedded_cbor_data_item_not_byte_string_wrapping", "body embedding rule must be explicit")


def check_source_documents_and_prose(v1_text: str, v2_text: str) -> None:
    require(DECISION_PATH.is_file(), f"missing Z2 decision document {DECISION_PATH}")
    require(SIGNOFF_PATH.is_file(), f"missing owner/Oracle signoff addendum {SIGNOFF_PATH}")
    decision_text = DECISION_PATH.read_text(encoding="utf-8")
    signoff_text = SIGNOFF_PATH.read_text(encoding="utf-8")

    for sentinel in ["## 4. `pgagent-envelope-cbor-v1` canonical 化规则全集", "## 5. 明确禁止值域", "pgagent-envelope-cbor-v1"]:
        require(sentinel in decision_text, f"Z2 decision document missing canonical-rule sentinel: {sentinel!r}")
    for sentinel in [
        "owner-delegated Oracle 方向级签认",
        "receipt-level bundle + no wrapper + CBOR-array preimage",
        "Oracle lanes **最初并不一致**",
        "prompt-exports/oracle-chat-2026-12-05-022410-new-chat-6616a4-4509.md",
        "prompt-exports/oracle-chat-2026-12-05-025404-new-chat-6616a4-384a.md",
        "不是 cryptographic proof by itself",
        "失败重审触发器",
    ]:
        require(sentinel in signoff_text, f"signoff addendum missing required sentinel: {sentinel!r}")

    for sentinel in V2_REQUIRED_SENTINELS:
        require(sentinel in v2_text, f"v2 missing required semantic sentinel: {sentinel!r}")
    for sentinel in V2_FORBIDDEN_SENTINELS:
        require(sentinel not in v2_text, f"v2 still contains forbidden pre-upgrade sentinel: {sentinel!r}")
    require("pending_z2_decision" in v1_text, "v1 no longer contains its historical pending-Z2 marker; v1 content drifted semantically")
    require("**v1-draft**" in v1_text, "v1 lost its v1-draft signature marker")


def check_ddl_static(v1_sql_text: str, v2_sql_text: str) -> None:
    require(v1_sql_text != v2_sql_text, "v2 DDL is byte-identical to v1; bundle-column upgrade missing")
    require("-- v26 Z1b pgagent_wasm catalog contract, v2-draft." in v2_sql_text, "v2 DDL missing v2-draft header")
    require("Shape authority: v26/contracts/schema/logical-schemas-v2.md" in v2_sql_text, "v2 DDL does not name logical-schemas-v2 as shape authority")
    require("pgagent_wasm_loader" in v2_sql_text and "pgagent_wasm_receipt_writer" in v2_sql_text, "DDL comments must register logical loader/receipt-writer roles")
    sql_code = "\n".join(line for line in v2_sql_text.splitlines() if not line.lstrip().startswith("--"))
    require(not re.search(r"\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:FUNCTION|TRIGGER)\b", sql_code, flags=re.I), "DDL must not create functions or triggers")
    require(not re.search(r"\bCREATE\s+(?:POLICY|RULE)\b", sql_code, flags=re.I), "DDL must not create policies or rules")
    require(not re.search(r"\b(?:CREATE\s+ROLE|GRANT\b|REVOKE\b)", sql_code, flags=re.I), "DDL must not implement roles or grants")
    tables = re.findall(r"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+pgagent_wasm\.([a-z_]+)", sql_code, flags=re.I)
    require(tables == EXPECTED_TABLES, f"DDL create-table sequence mismatch: {tables!r}")
    forbidden_tables = [name for name in tables if any(re.search(rf"(^|_){word}(_|$)", name) for word in COMPOSITION_WORDS)]
    require(not forbidden_tables, f"DDL creates composition-side tables: {forbidden_tables!r}")

    digest_columns = {
        "artifact": ["artifact_digest", "source_digest", "descriptor_digest"],
        "artifact_build": ["artifact_digest", "engine_fingerprint", "compiler_options_digest", "cwasm_digest"],
        "artifact_approval": ["artifact_digest", "build_policy_digest"],
        "artifact_build_attestation": ["artifact_digest", "engine_fingerprint", "compiler_options_digest", "cwasm_digest"],
        "step_receipt": ["artifact_digest", "source_digest", "cwasm_digest", "engine_fingerprint", "compiler_options_digest", "input_hash", "output_hash"],
        "step_receipt_query_log": ["query_handle_digest", "params_hash", "result_hash", "snapshot_evidence_digest"],
    }
    missing_digest_checks: list[str] = []
    for table_name, columns in digest_columns.items():
        block = extract_table_block(v2_sql_text, table_name)
        for column in columns:
            fragment = column + " ~ '^[0-9a-f]" + "{64}$'"
            if fragment not in block:
                missing_digest_checks.append(f"{table_name}.{column}")
    require(not missing_digest_checks, "missing fixed sha256-hex digest constraints: " + ", ".join(missing_digest_checks))

    query_log_block = extract_table_block(v2_sql_text, "step_receipt_query_log")
    require(f"query_seq >= 0 AND query_seq < {QUERY_LOG_CAP}" in query_log_block, "query-log structural cap constraint missing or mismatched")
    receipt_block = extract_table_block(v2_sql_text, "step_receipt")
    require("octet_length(budget_usage::text) <= 1024" in receipt_block, "budget_usage structural size cap missing")
    require("encode(sha256(source_blob), 'hex') = source_digest" in extract_table_block(v2_sql_text, "artifact"), "artifact inline source digest binding missing")
    require("encode(sha256(cwasm_blob), 'hex') = cwasm_digest" in extract_table_block(v2_sql_text, "artifact_build"), "artifact_build inline cwasm digest binding missing")

    require("output_hash text NOT NULL,\n    output_commitment_contract text NOT NULL,\n    fuel_consumed numeric(20,0) NOT NULL," in receipt_block, "bundle column must be inserted exactly after output_hash and before fuel_consumed")
    require("CONSTRAINT step_receipt_output_commitment_contract_closed_enum" in receipt_block, "bundle closed-enum constraint missing")
    require("output_commitment_contract = 'pgagent-output-commitment-cbor-v1'" in receipt_block, "bundle closed-enum constraint does not pin the only v2 value")
    require("COMMENT ON COLUMN pgagent_wasm.step_receipt.output_commitment_contract" in v2_sql_text, "bundle column audit-metadata comment missing")

    receipt_lower = receipt_block.lower()
    fk_refs = re.findall(r"references\s+pgagent_wasm\.([a-z_]+)", receipt_lower)
    require(set(fk_refs) <= ALLOWED_RECEIPT_FK_TABLES, f"receipt SQL has non-artifact-chain FK targets: {sorted(set(fk_refs) - ALLOWED_RECEIPT_FK_TABLES)}")
    for word in COMPOSITION_WORDS:
        require(not re.search(rf"references\s+[^\n;]*{word}", receipt_lower), f"receipt SQL appears to reference composition object containing {word!r}")


def load_lock() -> tuple[dict[str, Any], Path]:
    with LOCK_PATH.open("rb") as fh:
        lock = tomllib.load(fh)
    pg = lock.get("postgresql")
    require(isinstance(pg, dict), "toolchain lock missing [postgresql]")
    require(pg.get("status") == "available", "toolchain lock postgresql.status is not available")
    require(isinstance(pg.get("version"), str) and bool(pg.get("version")), "toolchain lock postgresql.version missing")
    bin_dir_value = pg.get("bin_dir")
    require(isinstance(bin_dir_value, str) and bin_dir_value, "toolchain lock postgresql.bin_dir missing")
    bin_dir = (ROOT / bin_dir_value).resolve()
    return pg, bin_dir


def verify_postgresql_toolchain(pg: dict[str, Any], bin_dir: Path) -> None:
    required = ["postgres", "initdb", "pg_ctl", "psql", "pg_config"]
    missing = [name for name in required if not (bin_dir / name).is_file() or not os.access(bin_dir / name, os.X_OK)]
    require(not missing, f"locked PostgreSQL bin_dir missing executables: {', '.join(missing)}")
    checks = [
        ("postgres", "server_version_output"),
        ("psql", "client_version_output"),
        ("pg_config", "pg_config_version_output"),
    ]
    for exe, key in checks:
        result = run([str(bin_dir / exe), "--version"], timeout=10)
        expected = pg.get(key)
        require(result["exit"] == 0, f"{exe} --version failed: {compact(result['text'])}")
        require(result["stdout"].strip() == expected, f"{exe} --version mismatch: expected {expected!r}, got {result['stdout'].strip()!r}")


class ScratchPostgres:
    def __init__(self, bin_dir: Path):
        self.bin_dir = bin_dir
        self.tmp: tempfile.TemporaryDirectory[str] | None = None
        self.root: Path | None = None
        self.data: Path | None = None
        self.sock: Path | None = None
        self.port = 0
        self.started = False

    def _stop_postmaster(self) -> str:
        if not self.data or not (self.data / "postmaster.pid").exists():
            return ""
        stop = run([
            str(self.bin_dir / "pg_ctl"),
            "-w", "-t", "20",
            "-D", str(self.data),
            "-m", "fast",
            "stop",
        ], timeout=30)
        if stop["exit"] != 0 and (self.data / "postmaster.pid").exists():
            stop = run([
                str(self.bin_dir / "pg_ctl"),
                "-w", "-t", "10",
                "-D", str(self.data),
                "-m", "immediate",
                "stop",
            ], timeout=20)
        if stop["exit"] != 0 or (self.data / "postmaster.pid").exists():
            return "scratch postmaster cleanup failed: " + compact(stop["text"])
        return ""

    def __enter__(self) -> "ScratchPostgres":
        self.tmp = tempfile.TemporaryDirectory(prefix="v26-z1b-v2-pg-")
        try:
            self.root = Path(self.tmp.name)
            self.data = self.root / "data"
            self.sock = self.root / "sock"
            self.sock.mkdir()
            probe = socket.socket()
            probe.bind(("127.0.0.1", 0))
            self.port = int(probe.getsockname()[1])
            probe.close()

            initdb = run([
                str(self.bin_dir / "initdb"),
                "-D", str(self.data),
                "--no-locale",
                "-E", "UTF8",
                "-U", "postgres",
            ], timeout=40)
            require(initdb["exit"] == 0, f"initdb failed: {compact(initdb['text'])}")

            sock_sql = str(self.sock).replace("'", "''")
            with (self.data / "postgresql.conf").open("a", encoding="utf-8") as conf:
                conf.write("\nlisten_addresses = ''\n")
                conf.write(f"unix_socket_directories = '{sock_sql}'\n")
                conf.write(f"port = {self.port}\n")
            start = run([
                str(self.bin_dir / "pg_ctl"),
                "-w", "-t", "25",
                "-D", str(self.data),
                "-l", str(self.root / "postgres.log"),
                "start",
            ], timeout=35)
            if start["exit"] != 0:
                log_path = self.root / "postgres.log"
                log = log_path.read_text(errors="replace") if log_path.exists() else ""
                raise CheckFailure("pg_ctl start failed: " + compact(start["text"] + "\n" + log))
            self.started = True
            return self
        except Exception:
            cleanup_error = self._stop_postmaster()
            if self.tmp:
                self.tmp.cleanup()
            if cleanup_error:
                print("scratch cleanup note after startup failure: " + cleanup_error, file=sys.stderr)
            raise

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        cleanup_error = self._stop_postmaster()
        if self.tmp:
            self.tmp.cleanup()
        if cleanup_error:
            if exc_type is None:
                raise CheckFailure(cleanup_error)
            print("scratch cleanup note: " + cleanup_error, file=sys.stderr)

    def psql(self, database: str, sql: str, *, tuples_only: bool = False, timeout: int = 30) -> dict[str, Any]:
        assert self.sock is not None
        argv = [
            str(self.bin_dir / "psql"),
            "-h", str(self.sock),
            "-p", str(self.port),
            "-U", "postgres",
            "-d", database,
            "-X",
            "-v", "ON_ERROR_STOP=1",
        ]
        if tuples_only:
            argv.extend(["-qAt"])
        argv.extend(["-f", "-"])
        return run(argv, input_text=sql, timeout=timeout)

    def psql_file(self, database: str, path: Path, *, timeout: int = 30) -> dict[str, Any]:
        assert self.sock is not None
        return run([
            str(self.bin_dir / "psql"),
            "-h", str(self.sock),
            "-p", str(self.port),
            "-U", "postgres",
            "-d", database,
            "-X",
            "-v", "ON_ERROR_STOP=1",
            "-f", str(path),
        ], timeout=timeout)

    def query_json(self, database: str, sql: str) -> Any:
        result = self.psql(database, sql, tuples_only=True)
        require(result["exit"] == 0, f"json query failed: {compact(result['text'])}")
        output = result["stdout"].strip()
        require(output, "json query returned empty output")
        try:
            return json.loads(output)
        except json.JSONDecodeError as exc:
            raise CheckFailure(f"json query returned invalid JSON: {compact(output)}") from exc


def compare_shape(pg: ScratchPostgres, inventory: dict[str, Any]) -> None:
    columns = pg.query_json(DB_NAME, r"""
SELECT coalesce(json_agg(json_build_object(
  'table', table_name,
  'column', column_name,
  'type', data_type,
  'nullable', is_nullable,
  'position', ordinal_position
) ORDER BY table_name, ordinal_position)::text, '[]')
FROM information_schema.columns
WHERE table_schema = 'pgagent_wasm';
""")
    actual_tables: dict[str, list[dict[str, Any]]] = {}
    for row in columns:
        actual_tables.setdefault(row["table"], []).append(row)
    inventory_tables = {table["name"]: table for table in inventory["tables"]}
    require(set(actual_tables) == set(inventory_tables), f"physical table set mismatch: actual={sorted(actual_tables)} expected={sorted(inventory_tables)}")

    problems: list[str] = []
    for table_name, spec in inventory_tables.items():
        actual_cols = sorted(actual_tables[table_name], key=lambda row: row["position"])
        expected_cols = spec["columns"]
        if [row["column"] for row in actual_cols] != [col["name"] for col in expected_cols]:
            problems.append(f"{table_name}: column order/name mismatch actual={[row['column'] for row in actual_cols]!r} expected={[col['name'] for col in expected_cols]!r}")
            continue
        for actual, expected in zip(actual_cols, expected_cols):
            if actual["type"] != expected["type"]:
                problems.append(f"{table_name}.{actual['column']}: type actual={actual['type']!r} expected={expected['type']!r}")
            actual_not_null = actual["nullable"] == "NO"
            if actual_not_null != expected["not_null"]:
                problems.append(f"{table_name}.{actual['column']}: not_null actual={actual_not_null} expected={expected['not_null']}")

    pk_rows = pg.query_json(DB_NAME, r"""
SELECT coalesce(json_agg(json_build_object(
  'table', c.relname,
  'column', a.attname,
  'position', keys.ordinality
) ORDER BY c.relname, keys.ordinality)::text, '[]')
FROM pg_constraint con
JOIN pg_class c ON c.oid = con.conrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
JOIN unnest(con.conkey) WITH ORDINALITY AS keys(attnum, ordinality) ON true
JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = keys.attnum
WHERE con.contype = 'p' AND n.nspname = 'pgagent_wasm';
""")
    actual_pks: dict[str, list[str]] = {}
    for row in sorted(pk_rows, key=lambda item: (item["table"], item["position"])):
        actual_pks.setdefault(row["table"], []).append(row["column"])
    for table_name, spec in inventory_tables.items():
        if actual_pks.get(table_name) != spec["primary_key"]:
            problems.append(f"{table_name}: primary key actual={actual_pks.get(table_name)!r} expected={spec['primary_key']!r}")
    require(not problems, "shape mismatch:\n" + "\n".join(problems))


def receipt_fk_checks(pg: ScratchPostgres) -> None:
    rows = pg.query_json(DB_NAME, r"""
SELECT coalesce(json_agg(json_build_object(
  'table', c.relname,
  'schema', n.nspname,
  'name', con.conname,
  'referenced_table', rc.relname,
  'referenced_schema', rn.nspname,
  'definition', pg_get_constraintdef(con.oid)
) ORDER BY c.relname, con.conname)::text, '[]')
FROM pg_constraint con
JOIN pg_class c ON c.oid = con.conrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
JOIN pg_class rc ON rc.oid = con.confrelid
JOIN pg_namespace rn ON rn.oid = rc.relnamespace
WHERE con.contype = 'f' AND n.nspname = 'pgagent_wasm';
""")
    receipt_fks = [row for row in rows if row["table"] == "step_receipt"]
    require(len(receipt_fks) == 4, f"step_receipt must have exactly four artifact-chain FKs, got {len(receipt_fks)}")
    for row in receipt_fks:
        require(row["referenced_schema"] == "pgagent_wasm", f"receipt FK {row['name']} leaves pgagent_wasm schema")
        require(row["referenced_table"] in ALLOWED_RECEIPT_FK_TABLES, f"receipt FK {row['name']} references non-artifact-chain table {row['referenced_table']}")
        lowered = row["definition"].lower()
        for word in COMPOSITION_WORDS:
            require(word not in lowered, f"receipt FK {row['name']} contains composition-side term {word!r}")
    query_log_fks = [row for row in rows if row["table"] == "step_receipt_query_log"]
    require(len(query_log_fks) == 1 and query_log_fks[0]["referenced_table"] == "step_receipt", "query-log child table must reference only step_receipt")


def hex64(ch: str) -> str:
    require(bool(re.fullmatch(r"[0-9a-f]", ch)), "hex64 helper requires one lowercase hex character")
    return ch * 64


ART = hex64("a")
SRC = hashlib.sha256(b"\x00").hexdigest()
DESC = hex64("c")
ENG = hex64("d")
COMP = hex64("e")
CW = hashlib.sha256(b"\x01").hexdigest()
POL = hex64("1")
INP = hex64("2")
OUT = hex64("3")
QH = hex64("4")
PARAMS = hex64("5")
RESULT = hex64("6")
SNAP = hex64("7")
ART2 = hex64("0")
SRC2 = hashlib.sha256(b"\x02").hexdigest()
DESC2 = hex64("9")
MISSING_ART = "deadbeef" * 8
WRONG_CW = "0123456789abcdef" * 4

APPROVAL_ID = "00000000-0000-4000-8000-000000000001"
ATTESTATION_ID = "00000000-0000-4000-8000-000000000002"
EXECUTION_ID = "00000000-0000-4000-8000-000000000010"
APPROVAL2_ID = "00000000-0000-4000-8000-000000000011"
BUILDER = "builder-test-1"


def sql_text_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def receipt_insert_sql(
    execution_id: str,
    *,
    attempt: int = 1,
    artifact: str = ART,
    source: str = SRC,
    cwasm: str = CW,
    engine: str = ENG,
    compiler: str = COMP,
    approval: str = APPROVAL_ID,
    attestation: str = ATTESTATION_ID,
    output_hash: str = OUT,
    fuel: int = 7,
    include_bundle: bool = True,
    bundle_value: str = BUNDLE_VALUE,
) -> str:
    columns = [
        "artifact_digest", "source_digest", "cwasm_digest", "engine_fingerprint", "compiler_options_digest",
        "approval_id", "build_attestation_id", "abi_version", "execution_id", "attempt",
        "input_hash", "output_hash",
    ]
    values = [
        sql_text_literal(artifact), sql_text_literal(source), sql_text_literal(cwasm), sql_text_literal(engine), sql_text_literal(compiler),
        sql_text_literal(approval), sql_text_literal(attestation), sql_text_literal("fiber@0.1.0"), sql_text_literal(execution_id), str(attempt),
        sql_text_literal(INP), sql_text_literal(output_hash),
    ]
    if include_bundle:
        columns.append(BUNDLE_COLUMN)
        values.append(sql_text_literal(bundle_value))
    columns.extend(["fuel_consumed", "budget_usage"])
    values.extend([str(fuel), f"'{{\"fuel_consumed\":{fuel}}}'::jsonb"])
    return (
        "INSERT INTO pgagent_wasm.step_receipt\n"
        "  (" + ", ".join(columns) + ")\n"
        "VALUES\n"
        "  (" + ", ".join(values) + ");\n"
    )


def positive_fixture_sql() -> str:
    return f"""
INSERT INTO pgagent_wasm.artifact
  (artifact_digest, source_digest, source_blob, source_ref, descriptor, descriptor_digest, status)
VALUES
  ('{ART}', '{SRC}', '\\x00'::bytea, NULL, '{{"kind":"z1b-v2-positive-fixture"}}'::jsonb, '{DESC}', 'registered');

INSERT INTO pgagent_wasm.artifact_build
  (artifact_digest, engine_fingerprint, compiler_options_digest, cwasm_digest, cwasm_blob, cwasm_ref, build_status)
VALUES
  ('{ART}', '{ENG}', '{COMP}', '{CW}', '\\x01'::bytea, NULL, 'built');

INSERT INTO pgagent_wasm.artifact_approval
  (approval_id, artifact_digest, approved_by, approved_at, policy_version, build_policy_digest, approved_builder_identity)
VALUES
  ('{APPROVAL_ID}', '{ART}', 'owner-test', '2026-12-03T00:00:00+00:00'::timestamptz, 'policy-v2', '{POL}', '{BUILDER}');

INSERT INTO pgagent_wasm.artifact_build_attestation
  (attestation_id, artifact_digest, engine_fingerprint, compiler_options_digest, cwasm_digest, artifact_approval_id, builder_identity, created_at)
VALUES
  ('{ATTESTATION_ID}', '{ART}', '{ENG}', '{COMP}', '{CW}', '{APPROVAL_ID}', '{BUILDER}', '2026-12-03T00:00:01+00:00'::timestamptz);

{receipt_insert_sql(EXECUTION_ID)}
INSERT INTO pgagent_wasm.step_receipt_query_log
  (execution_id, attempt, query_seq, query_handle_digest, params_hash, result_hash, row_count, bytes, snapshot_evidence_digest)
VALUES
  ('{EXECUTION_ID}', 1, 0, '{QH}', '{PARAMS}', '{RESULT}', 1, 32, '{SNAP}');

INSERT INTO pgagent_wasm.artifact
  (artifact_digest, source_digest, source_blob, source_ref, descriptor, descriptor_digest, status)
VALUES
  ('{ART2}', '{SRC2}', '\\x02'::bytea, NULL, '{{"kind":"z1b-v2-second-artifact"}}'::jsonb, '{DESC2}', 'registered');

INSERT INTO pgagent_wasm.artifact_approval
  (approval_id, artifact_digest, approved_by, approved_at, policy_version, build_policy_digest, approved_builder_identity)
VALUES
  ('{APPROVAL2_ID}', '{ART2}', 'owner-test', '2026-12-03T00:00:02+00:00'::timestamptz, 'policy-v2', '{POL}', '{BUILDER}');
"""


def attestation_insert(attestation_id: str, artifact: str = ART, eng: str = ENG, comp: str = COMP, cwasm: str = CW, approval: str = APPROVAL_ID, builder: str = BUILDER) -> str:
    return f"""
INSERT INTO pgagent_wasm.artifact_build_attestation
  (attestation_id, artifact_digest, engine_fingerprint, compiler_options_digest, cwasm_digest, artifact_approval_id, builder_identity, created_at)
VALUES
  ('{attestation_id}', '{artifact}', '{eng}', '{comp}', '{cwasm}', '{approval}', '{builder}', '2026-12-03T00:01:00+00:00'::timestamptz);
"""


def negative_cases() -> list[tuple[str, str, str]]:
    query_cap = f"""
INSERT INTO pgagent_wasm.step_receipt_query_log
  (execution_id, attempt, query_seq, query_handle_digest, params_hash, result_hash, row_count, bytes, snapshot_evidence_digest)
VALUES
  ('{EXECUTION_ID}', 1, {QUERY_LOG_CAP}, '{QH}', '{PARAMS}', '{RESULT}', 1, 32, '{SNAP}');
"""
    short_digest_artifact = f"""
INSERT INTO pgagent_wasm.artifact
  (artifact_digest, source_digest, source_blob, source_ref, descriptor, descriptor_digest, status)
VALUES
  ('abc', '{SRC}', NULL, 'fixture-ref', '{{}}'::jsonb, '{DESC}', 'registered');
"""
    bad_charset_artifact = f"""
INSERT INTO pgagent_wasm.artifact
  (artifact_digest, source_digest, source_blob, source_ref, descriptor, descriptor_digest, status)
VALUES
  ('{'A' * 64}', '{SRC}', NULL, 'fixture-ref', '{{}}'::jsonb, '{DESC}', 'registered');
"""
    build_missing_artifact = f"""
INSERT INTO pgagent_wasm.artifact_build
  (artifact_digest, engine_fingerprint, compiler_options_digest, cwasm_digest, cwasm_blob, cwasm_ref, build_status)
VALUES
  ('{MISSING_ART}', '{ENG}', '{COMP}', '{CW}', NULL, 'fixture-ref', 'built');
"""
    approval_missing_artifact = f"""
INSERT INTO pgagent_wasm.artifact_approval
  (approval_id, artifact_digest, approved_by, approved_at, policy_version, build_policy_digest, approved_builder_identity)
VALUES
  ('00000000-0000-4000-8000-000000000021', '{MISSING_ART}', 'owner-test', '2026-12-03T00:01:01+00:00'::timestamptz, 'policy-v2', '{POL}', '{BUILDER}');
"""
    return [
        ("attestation references nonexistent approval", attestation_insert("00000000-0000-4000-8000-000000000022", approval="00000000-0000-4000-8000-000000000099"), "artifact_build_attestation_exact_approval_builder_fk"),
        ("attestation references nonexistent build", attestation_insert("00000000-0000-4000-8000-000000000023", cwasm=WRONG_CW), "artifact_build_attestation_exact_build_fk"),
        ("build references nonexistent artifact", build_missing_artifact, "artifact_build_artifact_fk"),
        ("approval references nonexistent artifact", approval_missing_artifact, "artifact_approval_artifact_fk"),
        ("digest length error", short_digest_artifact, "artifact_digest_is_sha256_hex"),
        ("digest charset error", bad_charset_artifact, "artifact_digest_is_sha256_hex"),
        ("builder identity mismatches attestation approval binding", attestation_insert("00000000-0000-4000-8000-000000000024", builder="builder-test-2"), "artifact_build_attestation_exact_approval_builder_fk"),
        ("approval/build artifact mismatch", attestation_insert("00000000-0000-4000-8000-000000000025", approval=APPROVAL2_ID), "artifact_build_attestation_exact_approval_builder_fk"),
        ("receipt source digest mismatches artifact coordinate", receipt_insert_sql("00000000-0000-4000-8000-000000000012", source=QH), "step_receipt_exact_artifact_source_fk"),
        ("receipt cwasm digest mismatches build coordinate", receipt_insert_sql("00000000-0000-4000-8000-000000000013", cwasm=WRONG_CW), "step_receipt_exact_build_fk"),
        ("duplicate receipt same execution_id and attempt", receipt_insert_sql(EXECUTION_ID, output_hash=QH, fuel=8), "step_receipt_pkey"),
        ("query-log structural cap", query_cap, "step_receipt_query_log_seq_cap"),
        ("output commitment bundle missing", receipt_insert_sql("00000000-0000-4000-8000-000000000030", include_bundle=False), "null value in column \"output_commitment_contract\""),
        ("output commitment bundle invalid empty value", receipt_insert_sql("00000000-0000-4000-8000-000000000031", bundle_value=""), "step_receipt_output_commitment_contract_closed_enum"),
        ("output commitment bundle unknown value", receipt_insert_sql("00000000-0000-4000-8000-000000000032", bundle_value="pgagent-output-commitment-json-v1"), "step_receipt_output_commitment_contract_closed_enum"),
        ("output commitment bundle case variant", receipt_insert_sql("00000000-0000-4000-8000-000000000033", bundle_value="PGAGENT-OUTPUT-COMMITMENT-CBOR-V1"), "step_receipt_output_commitment_contract_closed_enum"),
    ]


def run_negative_cases(pg: ScratchPostgres) -> list[str]:
    failures: list[str] = []
    for label, sql, fragment in negative_cases():
        result = pg.psql(DB_NAME, sql)
        if result["exit"] == 0:
            failures.append(f"{label}: INSERT unexpectedly succeeded")
        elif fragment not in result["text"]:
            failures.append(f"{label}: failed but not by expected constraint/fragment {fragment!r}: {compact(result['text'])}")
    return failures


def contract_digest() -> str:
    return composite_digest(V2_DIGEST_INPUTS)


def main() -> int:
    try:
        for path in [V0_LOGICAL_PATH, V1_LOGICAL_PATH, V2_LOGICAL_PATH, V1_DDL_PATH, V2_DDL_PATH, DECISION_PATH, SIGNOFF_PATH, LOCK_PATH]:
            require(path.is_file(), f"missing required contract input {path}")
        v1_text = V1_LOGICAL_PATH.read_text(encoding="utf-8")
        v2_text = V2_LOGICAL_PATH.read_text(encoding="utf-8")
        v1_sql_text = V1_DDL_PATH.read_text(encoding="utf-8")
        v2_sql_text = V2_DDL_PATH.read_text(encoding="utf-8")
        require(v1_text != v2_text, "v2 logical contract is byte-identical to v1; upgrade content missing")

        check_snapshot_integrity()
        print("CHECK snapshot_integrity ok v0=v0-pinned v1=v1-pinned")

        check_digest_input_listing(v2_text)
        print(f"CHECK v2_digest_input_listing ok count={len(V2_DIGEST_INPUTS)}")

        carried_blocks = check_carry_forward(v1_text, v2_text)
        print(f"CHECK carry_forward_fidelity ok blocks={len(CARRIED_BLOCK_MARKERS)} inventory=insert_one_bundle_column")

        check_line_level_carry_forward(v1_text, v2_text)
        print(f"CHECK line_level_carry_forward ok retired_lines={sum(dict(V1_LINES_RETIRED_IN_V2).values())}")

        check_z2_machine_blocks(v2_text, carried_blocks)
        print("CHECK z2_envelope_output_hash_semantics ok")

        check_source_documents_and_prose(v1_text, v2_text)
        print("CHECK provenance_and_prose_sentinels ok")

        check_ddl_static(v1_sql_text, v2_sql_text)
        print("CHECK ddl_static_contract ok")

        pg_cfg, bin_dir = load_lock()
        verify_postgresql_toolchain(pg_cfg, bin_dir)
        print(f"CHECK locked_postgresql ok bin_dir={bin_dir}")

        inventory = extract_json_block(v2_text, "json-z1b-field-inventory")
        with ScratchPostgres(bin_dir) as pg:
            drop = pg.psql("postgres", f"DROP DATABASE IF EXISTS {DB_NAME};")
            require(drop["exit"] == 0, f"drop database failed: {compact(drop['text'])}")
            create = pg.psql("postgres", f"CREATE DATABASE {DB_NAME};")
            require(create["exit"] == 0, f"create database failed: {compact(create['text'])}")

            first = pg.psql_file(DB_NAME, V2_DDL_PATH, timeout=30)
            require(first["exit"] == 0, f"first v2 DDL install failed: {compact(first['text'])}")
            second = pg.psql_file(DB_NAME, V2_DDL_PATH, timeout=30)
            require(second["exit"] == 0, f"repeat v2 DDL install failed: {compact(second['text'])}")
            print("CHECK v2_ddl_install_reinstall ok")

            compare_shape(pg, inventory)
            print("CHECK logical_inventory_shape ok")

            receipt_fk_checks(pg)
            print("CHECK receipt_no_composition_fk ok")

            fixture = pg.psql(DB_NAME, positive_fixture_sql())
            require(fixture["exit"] == 0, f"positive trust-chain fixture with bundle column failed: {compact(fixture['text'])}")
            print("CHECK positive_trust_chain_bundle ok")

            negative_failures = run_negative_cases(pg)
            require(not negative_failures, "negative case failures:\n" + "\n".join(negative_failures))
            print(f"CHECK negative_cases ok count={len(negative_cases())} bundle_cases=4")

        digest = contract_digest()
        print(f"CHECK v2_digest_inputs ok count={len(V2_DIGEST_INPUTS)}")
        print(f"V2_CONTRACT_DIGEST {digest}")
        print("RESULT PASS")
        return 0
    except CheckFailure as exc:
        print(f"RESULT FAIL {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
