# V29 G5 spike 汇总 — `pgagent:component` 对齐轮（2026-12-25）

**任务起始 HEAD:** `2a794e13b93495448d90bbba7a07dc9fc6a4ed1b`
**最终实测 HEAD:** `7be919d9183cae066bb1eb67a0158b01eebf6c3a`（会话期间外部提交前进；本任务未 commit/push）
**本轮范围:** DIG-SECTION、DIG-SURFACE、`_integration` 与统一 declaration 候选合同。W1-ABI / CBOR-GOLDEN 未修改、未重跑，沿用各自既有报告。

## 1. 结果总表

| Spike / matrix | 本轮判定 | 最终实测 | Production admission |
|---|---|---|---|
| **DIG-SECTION** | **GO（候选实验）** | 两轮各 63/63；oracle 63/63；130 个 case JSON + extractor binary 一致 | 不得启用 |
| **DIG-SURFACE** | **GO（仅锁定 parser 坐标）** | 两轮各 84/84；oracle 38/38；78/78 clean reproduction；84/84 语义 summary 一致 | **INCONCLUSIVE / 不得启用** |
| **联合矩阵** | **GO（候选实验）** | 同一 actual bytes/parser coordinate，两轮各 23/23；23/23 semantic projection 一致 | 不得启用 |
| W1-ABI | 未改，沿用旧报告 | 旧 run-12/run-13 matrix 43/43、verify 53/53 | 不在本轮 |
| CBOR-GOLDEN | 未改，沿用旧报告 | 旧 199-case 双实现 agreement | 不在本轮 |

统一候选合同：

- `docs/designs/v29-g5-pgagent-component-declaration-v1.md`（**CANDIDATE**，不是 G0 freeze）。

详细报告：

- [DIG-SECTION](v29-g5-spike-dig-section-report.md)
- [DIG-SURFACE](v29-g5-spike-dig-surface-report.md)
- [W1-ABI（既有）](v29-g5-spike-w1-abi-report.md)
- [CBOR-GOLDEN（既有）](v29-g5-spike-cbor-golden-report.md)

原始证据位于 ignored 的 `v29/.scratch/g5-spikes/`；旧 run 未覆盖或删除。

## 2. 本轮关闭的分歧

### 2.1 唯一 declaration carrier

两 lane 现在均使用唯一顶层 `pgagent:component` custom section，payload 为闭合
canonical UTF-8 JSON。SURFACE 不再以 `component-type` + wasm-encoded WIT metadata
充当 declaration；旧载体有明确拒绝用例。

根字段固定为 `schema`、`schema_version`、`profile`、`component`、`imports`、
`exports`、`capabilities`；`component` 恰好包含 `package`、`version`、`world`。
派生 ABI 坐标为 `package@version#world`，不使用 parser 合成的
`root:component` / `root`，也不使用 manifest 证明 identity。

两侧 `pgagent_component.rs` 逐字相同，联合 preflight 验证 SHA-256：
`2169d31b2c27f91f998c4147088cc4d23c0e802009a2395df305f5b0b8d15016`。

### 2.2 Raw commitment vs canonical 编码

采用 **canonical-by-admission + raw-byte commitment**：parser 校验 re-encoding 与
原 payload 完全相等，否则拒绝；不会把输入规范化后放行，也不会用 re-encoded JSON
替代 artifact/section raw digest。

- `[]` 合法；`[ ]` → `noncanonical_encoding`；
- 非 canonical key order / escape → `noncanonical_encoding`；
- 未按 raw UTF-8 排序的 array → `noncanonical_array_order`；
- duplicate/missing/unknown fields、错误版本、limits 均 fail closed。

### 2.3 Digest framing 与职责

统一为 `SHA-256(domain || 0x00 || payload)`：

```text
artifact_digest = SHA-256(exact raw component bytes)             # raw artifact
section_digest  = SHA-256(/section domain || NUL || raw-record framed payload)
surface_digest  = SHA-256(/surface domain || NUL || canonical semantic payload)
```

SECTION 原 `domain + length-prefix`（无 NUL）与 SURFACE 的分歧已消除。四键
section map 仍是 raw physical records/capability span；surface 仍是 resolved semantic
graph。三者不可互换，approval/load 候选必须共同绑定。

### 2.4 Identity 与 actual/expected surface

Declaration 提供 package/version/world 和顶层名称，不再伪装成完整 WIT graph。
Actual/expected 校验包括：

1. declaration 与 independent expected WIT 的 package/version/world 相等；
2. declaration imports/exports 与 sorted actual resolved names 相等；
3. actual 与 expected 的完整 canonical surface 相等（签名、类型、resource、alias、
   ownership 等）；
4. core 要求 embedded + expected、空 imports/capabilities 和指定 ABI/world。

Expected-only digest 只能诊断，`binding_sufficient_for_admission=false`。

## 3. 联合矩阵实测

最终证据：`_integration/runs/joint-carrier-final-{1,2}/`，每轮 **23/23**，跨轮
`verify-compare.json` 为 23 cases、0 mismatches。矩阵独立重算 artifact raw digest、
section byte-range commitments 和 canonical surface payload digest。

| 组 | cases | 验证内容 |
|---|---|---|
| 基线与等价 | J01–J04 | body/metadata/type-index 变化时 artifact 与 section/surface 的独立关系 |
| ABI 身份 | J05–J08 | 旧/新 ABI 同 raw bytes、不同 declaration、expected-only 歧义、V29 relabel |
| 不一致 | J09、J15–J16、J18 | expected full surface、imports/exports、capabilities |
| schema/encoding/limits | J10–J14、J19 | canonical、duplicate、unknown、version、size、array order |
| 旧载体/坐标 | J17、J20 | `component-type` 拒绝、parser 坐标变化 fail closed |

基线 digest：

```text
artifact = 1cf86272d0cf288484015051cd95b9a10c8655e4080b98bc1397cdd953d6fd01
surface  = b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334
```

旧/新 core raw bytes 仍同为
`6f572861727327a9dcdf88edfaa6888b6e79a5fab723832cb48027b31e4644db`。
declaration 可绑定 admission identity，但 artifact/surface digest 不能证明原始
WIT producer provenance；relabel 是信任链问题，不是 surface 相等性反例。

## 4. 实际命令与 reproduction

均从仓库根执行、退出码 0：

```bash
python3 -I v29/.scratch/g5-spikes/dig-section/generate.py
python3 -I v29/.scratch/g5-spikes/dig-section/run.py all --run-id carrier-final-1
python3 -I v29/.scratch/g5-spikes/dig-section/run.py all --run-id carrier-final-2
python3 -I v29/.scratch/g5-spikes/dig-section/run.py verify \
  --run-id carrier-final-1 --compare-run-id carrier-final-2 --output verify-compare.json

python3 -I v29/.scratch/g5-spikes/dig-surface/generate.py
python3 -I v29/.scratch/g5-spikes/dig-surface/run.py all --run-id carrier-final-1
python3 -I v29/.scratch/g5-spikes/dig-surface/run.py all --run-id carrier-final-2

python3 -I v29/.scratch/g5-spikes/_integration/run.py all \
  --run-id joint-carrier-final-1 --section-run carrier-final-1 --surface-run carrier-final-1
python3 -I v29/.scratch/g5-spikes/_integration/run.py all \
  --run-id joint-carrier-final-2 --section-run carrier-final-2 --surface-run carrier-final-2
python3 -I v29/.scratch/g5-spikes/_integration/run.py verify \
  --run-id joint-carrier-final-2 --compare-run-id joint-carrier-final-1
```

`run.py all` 实际包含各 lane preflight/build/run/verify；Rust 均 locked + offline。
SURFACE 的 84-case 两轮语义比较另存于
`dig-surface/runs/carrier-final-semantic-comparison.json`。开发期失败轮
（HEAD preflight、错误优先级、B28 full matching、review 后的 5 个新增 case 和
verify 的 binary_size_limit digest 假设）均保留，没有写成 GO。

## 5. 剩余阻塞与边界

1. **G0 freeze 尚未发生。** 新合同、profile 和 limits 都是 candidate。
2. **Approval/provenance 尚未生产实现。** 必须绑定 expected WIT 独立内容承诺、
   declaration identity、artifact/section/surface、完整 profile/parser revision。
3. **Parser 升级未冻结。** 只承诺锁定坐标；V1 0.264.0 相同输出仅观察，不支持跨版本
   稳定声明。旧 admission facts 的 revision/recompute 规则仍待 G0/G5。
4. **Capabilities/G7 未冻结。** 正式词汇、host world 与授权语义不在本轮。
5. **SURFACE oracle 覆盖有限。** top-level function alias 与 cross-interface outer alias
   仍 primary-only；V0-A/V0-B resolver binary 不是 byte-identical。
6. **生产实现未开始。** 未打开 migration version 6，未实现 G5 executor/DDL，未验证
   PG runtime 行为。

**总结：本轮已关闭 declaration carrier 与 SECTION/SURFACE 对齐这一实验阻塞，并交付
两轮 63 + 84 + 23 case 的证据；但 G0 freeze、approval/trust chain、parser 升级策略和
生产实现仍未完成，所以 production admission 继续 INCONCLUSIVE / 禁用。**

本轮未修改 `_shared/**`、`w1-abi/**`、`cbor-golden/**`、`v29/wasm/**`、
`v29/migrations.py`、contracts/cordis/exec/runtime/tests、v26、G0 文件或 `uv.lock`；
保留所有无关工作区改动。
