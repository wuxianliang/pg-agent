# B1 r17b root 静态接受（源/资格、容量、包、合同 rebind）— 2026-11-16

**状态：`accepted: true`，仅静态。`production_authorized=false`、`b1_acceptance=false`、`m1_complete=false`。未启动 prefix/FULL/carrier/launchd/PG/provider，未写 Git。**

本接受对应 revision `r17b-wi3-rss4gib-01`。机器可读版本为 `docs/reviews/v25-m1-b1-root-r17-static-acceptance-2026-11-16.json`（15083B / `50f005ed7868ce9fd485ed9df9027c7545177147219fc0372d07d0870770f771`）。

## 接受依据

独立审阅会话 `88BE642D-A508-46D5-BAD7-7C3C8C935C78`（grok-4.7-build-fast-xhigh）对 r17b 静态包的结论为 `ACCEPTED_FOR_ROOT_STATIC_ACCEPTANCE`，12 项 finding 全部通过，`blocking: []`。对 contract rebind 的独立后续结论为 `ACCEPTED`（同样 `blocking: []`）。审阅方未写接受文件；其聊天结论由 root 转录，未改动任何包字节。root 另行直接复核：750/46 源身份（重跑 `b1_source_identity` 得同一 aggregate）、七 domain、R4 `check_count=1`、22 项边界控制、23 writer 与 B/A/D/C/R 算术、33459 行 index（0 缺失、0 mismatch、mode 一致）、三 lane 的 spec/validator pin 一致。

## 固定 pin

| 工件 | 大小 | SHA256 |
|---|---:|---|
| `r17b/FINAL-CAPACITY-SEAL.json` | 8253 | `e3dfede975cc3d90bafb31f04f8b7839a36618c20b9dfc6538016d621a785319` |
| `r17b/REVIEWABLE-STATIC-INDEX.json` | 12604273 | `d1f3c9d3b4ca0345e2666dd5d31aa935c95f9f818083d2183ecc7c23fd1e5bea` |
| `r17b/STAGE-RESULT.json` | 16785 | `63a3eb208f98ea13463447cf5bb6c8aee163af561bc769e3331cb3980b7f6985` |
| `r17b/FINAL-VERIFY-RECEIPT.json` | 4942 | `f2cfd5d3f74634675560c5fd500b3c8b87fd4888fd75d9982e1100f523a36674` |
| `r17b/HANDOFF-R17.json` | 12581456 | `54d8c52a7b85d4b205be6c0546351982040fbccb155199da011505fa87fc8796` |
| `r17b/HANDOFF-R17.md` | 5857 | `cc59b518577e78d0654d2508d3667b11a5cf356aad3779cd87b98ffc836a7585` |
| `r17b/RUNTIME-DELTA.json` | 3401 | `26f03582693ea945917889b6700b57f19805b02bd783b0c127c2d30a8b30cad6` |
| `r17/qualification/R4-REBIND-RECEIPT.json` | — | `6baf5cd636623930a985018fb6fb71dec1a638cc66dc2d06a1545fbb097bab37` |
| `r17/capacity/WRITE-SITE-INVENTORY.json` | — | `2c6d0d84d11325f78096004b808fd0c224bd26c792bba9e5366414d5ecd93fd7` |
| `r17/capacity/FORWARD-CAPACITY-R17.json` | — | `824ef2d474ce4e5e707b6944de3576b3dfc7bf9cff8f6b76af…` |

全部 pin 的精确 size/sha256/mode 见 JSON 的 `source/qualification/capacity/package/controls/contract_rebind` 域。

## 接受范围与边界

1. **源/资格**：aggregate `8ce4b7506b80eb421efe548dd39840797e322e6af6d2b7573a58457923495858`；750 文件/closure46；749 行与 P3 相同，仅 `v25/harness/m1_b1_process.py` 改变；design 1792B 反向例外未改变；七 domain 与有界 R4 成立。
2. **容量**：23 writer 全部有界；无 default-zero、无重复计费、无新计量；ΔR=0；full1 R=`2478190592`，full2 R=`2479206400`，prefix R=`183300096`。
3. **包**：r17b 为 thin-forward seal：index 固定 33459 行（33454 行在 `r17-wi3-rss4gib-01`，5 行在 r17b）；r17 13:19 的 seal/index/stage/handoff 属被取代的失败证据，不在 index 内；生产 lane 无 `run-01`、无 carrier/launchd/authority true；`instantiate()` 只在 controls 副本执行且 `label_submitted=false`。
4. **合同 rebind**：接受 `R17-RELEASE-CONTRACT.md` 与 `PREFIX-GATE-DECISION.md` 作为 r17 前向合同；FULL1 前必须有新的 fresh278 prefix 及其独立/root 接受；原 FFD 合同字节保持冻结，仅在其授权范围内被 r17 rebind 覆盖。

## 已记录的限制（不阻断静态接受）

- 生产未授权；fresh278/FULL1/FULL2 均未运行、未接受；B1 仍 UNVERIFIED，M1 INCOMPLETE。
- seal 的 F−R 只是可达性观察（free 17017065472、F−R 14537859072、margin 579215360），不是 launch gate。
- **三批序列所需的实际空闲空间大于当前可用量**：prefix 后 FULL1 的 `F−R>=13GiB` 与 run-free 8GiB 底线均不足。这是 launch 阻断，不是静态包缺陷；需单独决策空间处置。
- 三个 `LITERAL-SPEC.json` 的 `external_owner_evidence` 仍指向旧 owner 目录；该字段无运行时消费者，仅记录。
- 独立审阅未写 receipt 文件，其聊天 verdict 已转录。

## 下一步（未授权）

fresh278 prefix 的 prepare/root release/实际执行，须在空间门可满足后另行签发；FULL1 `C01-FULL1-REPLACEMENT-02` 唯一机会仍保留。任何 launch 不在本接受范围内。
