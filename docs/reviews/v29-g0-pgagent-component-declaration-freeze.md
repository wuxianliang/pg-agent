# V29 G0 `pgagent:component` Declaration Carrier — Scoped Freeze Index

| 项 | 值 |
|---|---|
| 日期 | 2026-12-26 |
| 状态 | **`declaration-carrier-frozen-v1`（scope-limited，2026-12-26）** |
| 索引性质 | **scoped freeze index**（仅覆盖 declaration carrier 四个文件），不是 root G0 的 25-artifact inventory |
| root G0 body | **candidate / not signed（未冻结）** —— 不因本索引变更 |
| root G0 freeze index | `docs/reviews/v29-g0-reference-freeze.md`（作为 G0 body 记录被引用，本索引不修改它） |

本索引是 V29 G0 declaration carrier 的 scope-limited freeze 记录。它需要存在，
是因为 root G0 freeze index（`docs/reviews/v29-g0-reference-freeze.md`）的 25 行
inventory 与其三个 companion digest 被 `v29/migrations.py` 硬编码，不能在 root G0
处变更；因此 carrier 的冻结记录为一个独立 scoped index，而不是修改 root index。

## 1. Scope 与双态声明

- **root G0 body 仍为 `candidate / not signed（未冻结）`**：本索引不签认、不修改
  也不重新汇总 root 25-artifact inventory。
- **本索引只冻结 declaration carrier**（下表 4 个文件）的精确字节，状态
  `declaration-carrier-frozen-v1`（scope-limited，2026-12-26）。
- 冻结不禁用、也不放行 G5/G6/G7 的任何生产实现路径；`executable: false` vector 与
  closed vectors 的执行状态均未改变。

## 2. Frozen artifact table（4 rows）

| artifact | SHA-256（frozen-v1 精确字节） | 状态 |
|---|---|---|
| `docs/designs/v29-g5-pgagent-component-declaration-v1.md` | `7bd947b5ffdc0fe75cd182be15c4e36ec8d445e3215793e4412e5d448fe58f89` | frozen-v1 |
| `docs/designs/v29-g0/pgagent-component/profile-v29-wasm-admission-profile-v1.md` | `d281d8e8fd6d9c73d0c2825b0b4d644c3930b0c842e30ba8a6c898f5957acd24` | frozen-v1 |
| `docs/designs/v29-g0/pgagent-component/limits-v29-wasm-admission-profile-v1.md` | `64caeed6600d237afb298d411434683550df55d6a476b1387630fc377359b592` | frozen-v1 |
| `docs/designs/v29-g0/pgagent-component/expected-wit-contract-v1.md` | `916dbe03732a3d7a5bf775ef16d63d98da44947d5e2ef5fa4901bdcd25b4871e` | frozen-v1 |

本文件自身**不是** inventory row：与 root index 相同的 self-digest recursion 理由，
本索引不 pin 自己的字节。

## 3. Frozen 含义

1. 上表 4 个文件的字节在所列 SHA-256 下冻结；任何对这些文件的字节改动都会使
   `docs/designs/v29-g0/validate_pgagent_component_freeze.py` 失败。
2. 后续**语义**变更（profile v2、新 parser coordinate、limits 调整、expected WIT
   规则变化等）MUST 走新的 version identifier 与新的文件路径（new profile version
   + new path + new freeze segment），**MUST NOT 原地刷新本表 digest**。
3. 不允许通过修改本合同/载体文件的字节后重算上表来「让 validator 通过」；若语义
   变更确有必要，新建 v2 文档与新的 scoped freeze 索引。
4. 冻结只承诺字节完整性，不承诺实现、执行或验收。

## 4. 显式 non-claims

本 scoped freeze **不**声称、**不**冻结、**不**改变：

1. 不冻结 root G0：`docs/reviews/v29-g0-reference-freeze.md` 的 25-artifact
   inventory、状态仍是 `candidate / not signed`，本索引不修改它；
2. 不冻结 G5/G6/G7 实现、executor、DDL 或 migration version 6；
3. 不启用 production admission，也不建立或启用 approval / trust chain；
4. 不声称跨 parser 版本稳定；frozen parser coordinate 仍为 single frozen
   coordinate，其它坐标 fail closed；
5. 不关闭也不改变 deviation ledger 里的 D1、D2、D4–D10；
6. 不把任何 `executable: false` vector 或 closed vectors 变成执行证据；
7. 不声称作者身份（author）或 provenance；declaration 本身不证明作者或来源。

## 5. Supersession 规则

- 新的 carrier 版本（如 profile v2 / limits v2 / expected WIT v2）通过**新路径**与
  **新 scoped freeze index** 出现；新索引必须显式声明其 supersede 的旧文件路径与
  digest；
- 旧文件与旧索引保留原字节与状态，不删除、不改写、不在原地刷新 digest；
- 允许并存：旧 carrier 在其声明的上下文中仍有效，新 carrier 在新上下文中有效；
  若 context 不一致，两者均保留、互不 supersede（对应 profile §6 R10）；
- root G0 的 25-artifact inventory 的 supersede 只能走 root G0 自身的 owner 流程，
  不在本索引权限内。

## 6. Rollback 规则

- 回滚只通过 `git revert` 对应的 carrier commit；回滚后必须重新运行
  `validate_pgagent_component_freeze.py` 与 `validate_g0_artifacts.py` 确认状态；
- **不允许**原地编辑本索引 §2 的 digest 字段去匹配被改动的文件；那会把冻结变成
  可伪造声明；
- 不允许用 force-push、reset --hard 或改写既有 evidence 的方式回滚；
- 回滚同样不改变 root G0 的 `candidate / not signed` 状态。

## 7. Root G0 记录引用

G0 body 记录的权威索引是 `docs/reviews/v29-g0-reference-freeze.md`；它覆盖 5 份
合同、3 份评审记录、9 个 vector artifact files 与 8 个 SQL artifact files 共 25 行
inventory。本 scoped index 只引用它作为 G0 body 记录，不复制、不重述、不修改其
inventory 或 companion digest。

## 8. Validation

```bash
python3 docs/designs/v29-g0/validate_pgagent_component_freeze.py
```

通过时输出稳定终结行：

```text
pgagent_component_freeze=pass artifacts=4 index=docs/reviews/v29-g0-pgagent-component-declaration-freeze.md
```

validator 只读、独立（stdlib only），不 import、不修改
`docs/designs/v29-g0/validate_g0_artifacts.py`。任何 path 缺失、digest 不匹配、
表行格式异常或 index 自列都会非零退出并打印原因。
