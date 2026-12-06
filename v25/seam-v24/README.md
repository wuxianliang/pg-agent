# V25 E4a — V24 neutral/fixture seam

本目录是 E4a 的离线、静态、fixture-only 接缝校验。它把 V25 外部执行核心与 V24 line-json/tool outcome 的逻辑概念映射到 neutral seam vocabulary，并显式记录 semantic loss 与 adapter gap。

## 边界

- 不读取或写入 V24 数据库、effect 表、journal、生产 worker 或真实 plugin；
- 不调用网络、provider 或外部进程 backend；
- 不实现、也不授权实现物理 adapter；
- 不宣称 byte parity、shadow compatibility、UI compatibility 或 provider compatibility；
- 只做本地 strict JSON fixture 校验与 conformance artifact 生成。

## 文件

- `check_seam.py`：无第三方依赖 Python checker；手工执行 strict JSON、闭集、排序、digest、manifest/receipt/coverage 交叉引用与十个 seam 规则检查；
- `fixtures/v24_neutral_vectors.json`：十个闭集向量 `E4A-SEAM-001`..`E4A-SEAM-010`；
- `conformance/e4a_manifest.json`：pin 设计文件与 vector bytes 的 manifest；
- `conformance/e4a_receipt.json`：最近一次 checker 正例运行 receipt；
- `conformance/e4a_coverage.json`：`R-SEAM-V24` coverage row；
- `conformance/e4a_negative_evidence.json`：十个 mutation/negative case 的拒绝证据，只含安全分类，不含 raw stderr 或敏感内容。

## 运行

从仓库根执行：

```bash
python3 v25/seam-v24/check_seam.py \
  --vectors v25/seam-v24/fixtures/v24_neutral_vectors.json \
  --manifest v25/seam-v24/conformance/e4a_manifest.json \
  --receipt-out v25/seam-v24/conformance/e4a_receipt.json \
  --coverage-out v25/seam-v24/conformance/e4a_coverage.json \
  --negative-out v25/seam-v24/conformance/e4a_negative_evidence.json
```

退出码 0 表示：

- 10/10 正例 seam vectors pass；
- 10/10 negative mutation checks 被 checker 拒绝；
- `R-SEAM-V24` coverage complete；
- `external_io_count=0`、`retry_count=0`。

checker 每次运行都会重新生成 canonical conformance artifacts。生成文件无 trailing newline，文件权限为 0600；`conformance/` 目录权限为 0700。

## 映射口径

E4a 采用保守分类：

- **exact**：仅限显式窄子集，例如 invoke 顶层 frame key closure，以及 V25 `meta` 缺省/空对象/仅 `wall_ms` 是 V24 transport object-meta 的单向兼容子集；
- **neutral**：逻辑 outcome/debt/frame-args 映射需要 neutral vocabulary、前提条件或显式 semantic loss；
- **unsupported**：V24 `prepare`/`release`/`inspect` 在 V25 invoke-only profile 中无映射；V24 claim token、effect 状态与 V25 `ExecutionRecord`/`DispatchPermit` 无一一物理映射；不得把 V24 stderr 超限分类或宽松 object-meta 当作等价语义。

详细 file:line 与 digest pin 见 `docs/reviews/v25-v24-neutral-seam-2026-12-07.md`。
