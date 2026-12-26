---
id: v29-fb-batch1-verification-plan
type: verification-plan
status: superseded_historical_note
date: 2026-12-15
prepared_at: 2026-12-15T20:00:08+08:00
---

> **SUPERSEDED / NOT AN AUTHORIZATION GATE (2026-12-16):** This file is a historical working note only. Do not use it to require umbrella authorization, action-specific activation, immediate owner confirmation, exact path authorization, authorization digests, or owner signoff. See `docs/plans/v29-personal-governance-reset-2026-12-16.md` and `AGENTS.md`. Direct user instructions in the current conversation are sufficient for ordinary local experimental work.

# V29 FB batch-1 OD-FB-07 exact verification plan（prepared, not executed）

状态：**umbrella_authorized / not_activated / activation_pending_preconditions**。本计划定义 OD-FB-07 可逐项激活的 exact verification subscopes；它没有执行任何 audit、spike、test、migration 或数据库操作。任何子项启动前仍需要 action-specific activation record 与即时 owner confirmation。

## 1. 固定输入与全局边界

状态机（本文与 decision record 使用同一语义）：

- `umbrella_authorized`：owner 已给出原则授权/授权意向；它不是 evidence、不是 activation、不是 gate pass。
- `not_activated`：范围已被 umbrella 覆盖，但尚未开工。
- `activation_pending_preconditions`：仍等待 exact activation record、即时 owner confirmation、tool/input/harness/fixture digest 或 scratch/no-go preconditions。
- `decision_evidence_pending`：batch-2 或具体 change batch 仍等待 target audit/spike/verification evidence 与独立裁决；不得写成已批准。
- `not_authorized`：只用于真正越权或范围外动作；不得用它描述已被 umbrella 覆盖但尚未激活的 verification subscope。

- repository baseline commit: `cb389bcf5e65ef74667bd8ee8599f8f584d60d60`
- pre-decision input bundle manifest: `docs/reviews/v29-fb-batch1-pre-decision-input-bundle-2026-12-15.md`
- pre-decision input bundle canonical digest: `3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670`
- owner umbrella authorization record: `docs/reviews/v29-fb-batch1-owner-authorization-2026-12-15.md`
- scratch root common prefix: `v29/.scratch/fb-batch1-2026-12-15/`（当前不创建）
- 本计划的 execution 边界：live target connections、外部网络、真实 provider、production write、managed/persistent target migration apply、executable schema/migration implementation、已有对象 destructive cleanup、P1/P2/P4/P5/0006 implementation、algorithm freeze 与 gate pass 均仍处于 `decision_evidence_pending` 和/或 `activation_pending_preconditions`；它们不因 umbrella authorization 而可执行。真正超出 owner umbrella 与 change-flow 范围的动作才是 `not_authorized`。报告路径仅以本文 §2 exact path matrix rows 为准；任何 glob/模式字符串本身不是授权。

## 2. Canonical path matrix

canonical line 格式：`<subscope>|<operation>|<path>`；operation 只含 `R/C/M/D`。canonical digest 输入为第一行 `v29-fb-batch1-path-matrix-v1` 加以下行，每行 LF 结尾。该 digest 不包含本文件自身。

path matrix canonical digest: `74b4509146967d1de39c62435a5bc2d4974eef1a49b34f0bba036012ee0117f3`（由 detached digest artifact 与 decision record 同步引用；canonical 输入不包含本文件自身）。

activation/no-go 时可读取的 current post-decision artifact set 已由上方 `ALL|R` exact rows 显式列出：current decision record、owner authorization、verification plan 自身、prestart、scope snapshot、detached digest artifact、input bundle。该授权只覆盖读取路径；各文件 hash 与 canonical digest 由 detached digest artifact 或外部 activation/run evidence 承载。把 detached digest artifact 列入可读路径不把它并入 decision bundle canonical input，也不产生自引用。

```text
ALL|R|docs/plans/v29-g0-g1-foundation-baseline-decision-2026-12-15.md
ALL|R|docs/reviews/v29-fb-batch1-owner-authorization-2026-12-15.md
ALL|R|docs/reviews/v29-fb-batch1-verification-plan-2026-12-15.md
ALL|R|docs/reviews/v29-fb-prestart-preparation-2026-12-15.md
ALL|R|docs/reviews/v29-g1r-scope-matrix-snapshot-2026-12-15.md
ALL|R|docs/reviews/v29-fb-batch1-decision-bundle-digest-2026-12-15.txt
ALL|R|docs/reviews/v29-fb-batch1-pre-decision-input-bundle-2026-12-15.md
INV-OFFLINE|C|v29/.scratch/fb-batch1-2026-12-15/inv-offline/
INV-OFFLINE|C|v29/.scratch/fb-batch1-2026-12-15/inv-offline/harness/inventory_assessment.py
INV-OFFLINE|C|v29/.scratch/fb-batch1-2026-12-15/inv-offline/fixtures/
INV-OFFLINE|C|v29/.scratch/fb-batch1-2026-12-15/inv-offline/fixtures/manifest.json
INV-OFFLINE|C|v29/.scratch/fb-batch1-2026-12-15/reports/inv-offline-raw-evidence.json
INV-OFFLINE|C|docs/reviews/v29-fb-inv-offline-report-2026-12-15.md
INV-OFFLINE|D|v29/.scratch/fb-batch1-2026-12-15/inv-offline/
HIST-REVAL|C|v29/.scratch/fb-batch1-2026-12-15/hist-reval/
HIST-REVAL|C|v29/.scratch/fb-batch1-2026-12-15/hist-reval/harness/historical_revalidate.py
HIST-REVAL|C|v29/.scratch/fb-batch1-2026-12-15/hist-reval/fixtures/
HIST-REVAL|C|v29/.scratch/fb-batch1-2026-12-15/hist-reval/fixtures/manifest.json
HIST-REVAL|C|v29/.scratch/fb-batch1-2026-12-15/reports/hist-reval-raw-evidence.json
HIST-REVAL|C|docs/reviews/v29-fb-hist-reval-report-2026-12-15.md
HIST-REVAL|D|v29/.scratch/fb-batch1-2026-12-15/hist-reval/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-dryrun/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-dryrun/harness/mig_dryrun_harness.py
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-dryrun/fixtures/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-dryrun/fixtures/manifest.json
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/reports/mig-dryrun-raw-evidence.json
MIG-DRYRUN|C|docs/reviews/v29-fb-mig-dryrun-report-2026-12-15.md
MIG-DRYRUN|D|v29/.scratch/fb-batch1-2026-12-15/mig-dryrun/
FV2-STATIC|C|v29/.scratch/fb-batch1-2026-12-15/fv2-static/
FV2-STATIC|C|v29/.scratch/fb-batch1-2026-12-15/fv2-static/harness/fv2_static_check.py
FV2-STATIC|C|v29/.scratch/fb-batch1-2026-12-15/fv2-static/fixtures/
FV2-STATIC|C|v29/.scratch/fb-batch1-2026-12-15/fv2-static/fixtures/manifest.json
FV2-STATIC|C|v29/.scratch/fb-batch1-2026-12-15/reports/fv2-static-raw-evidence.json
FV2-STATIC|C|docs/reviews/v29-fb-fv2-static-report-2026-12-15.md
FV2-STATIC|D|v29/.scratch/fb-batch1-2026-12-15/fv2-static/
FV2-PROFILE|C|v29/.scratch/fb-batch1-2026-12-15/fv2-profile/
FV2-PROFILE|C|v29/.scratch/fb-batch1-2026-12-15/fv2-profile/harness/fv2_profile_check.py
FV2-PROFILE|C|v29/.scratch/fb-batch1-2026-12-15/fv2-profile/fixtures/
FV2-PROFILE|C|v29/.scratch/fb-batch1-2026-12-15/fv2-profile/fixtures/manifest.json
FV2-PROFILE|C|v29/.scratch/fb-batch1-2026-12-15/reports/fv2-profile-raw-evidence.json
FV2-PROFILE|C|docs/reviews/v29-fb-fv2-profile-report-2026-12-15.md
FV2-PROFILE|D|v29/.scratch/fb-batch1-2026-12-15/fv2-profile/
FV2-REGRESSION|C|v29/.scratch/fb-batch1-2026-12-15/fv2-regression/
FV2-REGRESSION|C|v29/.scratch/fb-batch1-2026-12-15/fv2-regression/harness/fv2_regression_harness.py
FV2-REGRESSION|C|v29/.scratch/fb-batch1-2026-12-15/fv2-regression/fixtures/
FV2-REGRESSION|C|v29/.scratch/fb-batch1-2026-12-15/fv2-regression/fixtures/manifest.json
FV2-REGRESSION|C|v29/.scratch/fb-batch1-2026-12-15/reports/fv2-regression-raw-evidence.json
FV2-REGRESSION|C|docs/reviews/v29-fb-fv2-regression-report-2026-12-15.md
FV2-REGRESSION|D|v29/.scratch/fb-batch1-2026-12-15/fv2-regression/
FV2-NONFILE|C|v29/.scratch/fb-batch1-2026-12-15/fv2-nonfile/
FV2-NONFILE|C|v29/.scratch/fb-batch1-2026-12-15/fv2-nonfile/harness/nonfile_key_check.py
FV2-NONFILE|C|v29/.scratch/fb-batch1-2026-12-15/fv2-nonfile/fixtures/
FV2-NONFILE|C|v29/.scratch/fb-batch1-2026-12-15/fv2-nonfile/fixtures/manifest.json
FV2-NONFILE|C|v29/.scratch/fb-batch1-2026-12-15/reports/fv2-nonfile-raw-evidence.json
FV2-NONFILE|C|docs/reviews/v29-fb-fv2-nonfile-report-2026-12-15.md
FV2-NONFILE|D|v29/.scratch/fb-batch1-2026-12-15/fv2-nonfile/
G1R-SCOPE|C|v29/.scratch/fb-batch1-2026-12-15/g1r-scope/
G1R-SCOPE|C|v29/.scratch/fb-batch1-2026-12-15/g1r-scope/harness/g1r_scope_check.py
G1R-SCOPE|C|v29/.scratch/fb-batch1-2026-12-15/g1r-scope/fixtures/
G1R-SCOPE|C|v29/.scratch/fb-batch1-2026-12-15/g1r-scope/fixtures/manifest.json
G1R-SCOPE|C|v29/.scratch/fb-batch1-2026-12-15/reports/g1r-scope-raw-evidence.json
G1R-SCOPE|C|docs/reviews/v29-fb-g1r-scope-report-2026-12-15.md
G1R-SCOPE|D|v29/.scratch/fb-batch1-2026-12-15/g1r-scope/
G1R-RUNNER|C|v29/.scratch/fb-batch1-2026-12-15/g1r-runner/
G1R-RUNNER|C|v29/.scratch/fb-batch1-2026-12-15/g1r-runner/harness/g1r_runner_harness.py
G1R-RUNNER|C|v29/.scratch/fb-batch1-2026-12-15/g1r-runner/fixtures/
G1R-RUNNER|C|v29/.scratch/fb-batch1-2026-12-15/g1r-runner/fixtures/manifest.json
G1R-RUNNER|C|v29/.scratch/fb-batch1-2026-12-15/reports/g1r-runner-raw-evidence.json
G1R-RUNNER|C|docs/reviews/v29-fb-g1r-runner-report-2026-12-15.md
G1R-RUNNER|D|v29/.scratch/fb-batch1-2026-12-15/g1r-runner/
G1R-SESSION|C|v29/.scratch/fb-batch1-2026-12-15/g1r-session/
G1R-SESSION|C|v29/.scratch/fb-batch1-2026-12-15/g1r-session/harness/g1r_session_harness.py
G1R-SESSION|C|v29/.scratch/fb-batch1-2026-12-15/g1r-session/fixtures/
G1R-SESSION|C|v29/.scratch/fb-batch1-2026-12-15/g1r-session/fixtures/manifest.json
G1R-SESSION|C|v29/.scratch/fb-batch1-2026-12-15/reports/g1r-session-raw-evidence.json
G1R-SESSION|C|docs/reviews/v29-fb-g1r-session-report-2026-12-15.md
G1R-SESSION|D|v29/.scratch/fb-batch1-2026-12-15/g1r-session/
W1-ABI|C|v29/.scratch/fb-batch1-2026-12-15/w1-abi/
W1-ABI|C|v29/.scratch/fb-batch1-2026-12-15/w1-abi/harness/w1_abi_spike_harness.py
W1-ABI|C|v29/.scratch/fb-batch1-2026-12-15/w1-abi/fixtures/
W1-ABI|C|v29/.scratch/fb-batch1-2026-12-15/w1-abi/fixtures/manifest.json
W1-ABI|C|v29/.scratch/fb-batch1-2026-12-15/reports/w1-abi-raw-evidence.json
W1-ABI|C|docs/reviews/v29-fb-w1-abi-report-2026-12-15.md
W1-ABI|D|v29/.scratch/fb-batch1-2026-12-15/w1-abi/
DIG-SECTION|C|v29/.scratch/fb-batch1-2026-12-15/dig-section/
DIG-SECTION|C|v29/.scratch/fb-batch1-2026-12-15/dig-section/harness/dig_section_harness.py
DIG-SECTION|C|v29/.scratch/fb-batch1-2026-12-15/dig-section/fixtures/
DIG-SECTION|C|v29/.scratch/fb-batch1-2026-12-15/dig-section/fixtures/manifest.json
DIG-SECTION|C|v29/.scratch/fb-batch1-2026-12-15/reports/dig-section-raw-evidence.json
DIG-SECTION|C|docs/reviews/v29-fb-dig-section-report-2026-12-15.md
DIG-SECTION|D|v29/.scratch/fb-batch1-2026-12-15/dig-section/
DIG-SURFACE|C|v29/.scratch/fb-batch1-2026-12-15/dig-surface/
DIG-SURFACE|C|v29/.scratch/fb-batch1-2026-12-15/dig-surface/harness/dig_surface_harness.py
DIG-SURFACE|C|v29/.scratch/fb-batch1-2026-12-15/dig-surface/fixtures/
DIG-SURFACE|C|v29/.scratch/fb-batch1-2026-12-15/dig-surface/fixtures/manifest.json
DIG-SURFACE|C|v29/.scratch/fb-batch1-2026-12-15/reports/dig-surface-raw-evidence.json
DIG-SURFACE|C|docs/reviews/v29-fb-dig-surface-report-2026-12-15.md
DIG-SURFACE|D|v29/.scratch/fb-batch1-2026-12-15/dig-surface/
CBOR-GOLDEN|C|v29/.scratch/fb-batch1-2026-12-15/cbor-golden/
CBOR-GOLDEN|C|v29/.scratch/fb-batch1-2026-12-15/cbor-golden/harness/cbor_golden_harness.py
CBOR-GOLDEN|C|v29/.scratch/fb-batch1-2026-12-15/cbor-golden/fixtures/
CBOR-GOLDEN|C|v29/.scratch/fb-batch1-2026-12-15/cbor-golden/fixtures/manifest.json
CBOR-GOLDEN|C|v29/.scratch/fb-batch1-2026-12-15/reports/cbor-golden-raw-evidence.json
CBOR-GOLDEN|C|docs/reviews/v29-fb-cbor-golden-report-2026-12-15.md
CBOR-GOLDEN|D|v29/.scratch/fb-batch1-2026-12-15/cbor-golden/
```

## 3. Harness/fixture bootstrap authorization boundary

各子项只有在其 action-specific activation record 生效后，才可在该子项独占 scratch root 内创建 test-only harness/fixture。允许创建的对象仅限 §2 path matrix 中的 exact harness path、`fixtures/` 目录与 `fixtures/manifest.json`；如需更多 fixture 文件，必须仍位于该子项 `fixtures/` 目录内，并在执行验证动作前逐项写入 `fixtures/manifest.json` 的 path/sha256/role。创建后立即计算 harness 与 fixture digest，写入 activation/run evidence；只有 digest 固定并复核无误后，才允许执行验证动作本身。

该 bootstrap 只允许 scratch 内 test-only 文件；不得创建或修改仓库源码实现、SQL、migration、frozen contract、central catalog 或 signed evidence。若某子项必须依赖仓库源码新增实现才能运行，则该子项停止为 `decision_evidence_pending` 或 `activation_pending_preconditions`，不得借 bootstrap 夹带实现。

## 4. 子项验证计划

### INV-OFFLINE — offline target inventory assessment

- status: **umbrella_authorized / not_activated / activation_pending_preconditions**
- exact scope: Compile an offline inventory assessment from existing documents and future owner/operator declarations; identify completeness gaps and exclusion reasons. This is not a live audit.
- tool/commit or input identity: existing decision record §6.2–§6.4, G1/G1-R evidence rows in the input bundle, and owner/operator inventory declarations `<pending-not-executed>`; repository commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60` plus pre-decision input bundle canonical digest `3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670`; no network download or dependency installation.
- harness/fixture identity: `inventory_assessment.py` harness `<pending-not-executed>`; fixture=owner inventory YAML template `<pending-not-executed>`.
- scratch root: `v29/.scratch/fb-batch1-2026-12-15/inv-offline/`（当前不得存在；仅在 activation 后创建，mode 0700）
- report path: raw `v29/.scratch/fb-batch1-2026-12-15/reports/inv-offline-raw-evidence.json`；public-safe `docs/reviews/v29-fb-inv-offline-report-2026-12-15.md`（均为未来输出，当前不存在）
- file operation matrix: R=approved input-bundle rows only; C=only the listed scratch root, exact harness/fixture bootstrap paths, raw evidence and public report; M=none; D=only the subscope-owned disposable scratch root after evidence capture; frozen contracts, SQL, migrations, receipt history and review artifacts are never modified.
- isolation/non-persistence: subscope-owned scratch only; no reuse across subscopes; no managed-target registration; process environment must strip provider keys and PG* connection variables; scratch is destroyed or released only after evidence capture.
- failure exit: any missing exact input/digest, non-empty or symlinked scratch root, unexpected write, network/provider/live-target requirement, or negative-control failure => stop immediately, preserve raw evidence, exit nonzero, mark subscope failed/not_validated.
- evidence retention: raw evidence stays private mode 0700/0600 under the scratch report root; public report contains only status, counts, digests, tool/input identity and failure class; no secrets, DSN, prompt/content/reasoning, artifact bytes or business rows.
- prohibitions: no external network, no real provider, no live managed/persistent/manual/production target connection, no production write, no existing-object destructive cleanup, no reference SQL execution as migration, no version 6/7 target apply, no P1/P2/P4/P5/0006 implementation, no gate-pass claim; any live connection attempt, DSN/host/port collection or business-data read.

### HIST-REVAL — historical evidence independent revalidation

- status: **umbrella_authorized / not_activated / activation_pending_preconditions**
- exact scope: Independently parse exact commit/snapshot inputs and compare historical schema validity, evidence authenticity, current candidate regression and owner signoff as four separate conclusions.
- tool/commit or input identity: exact commit `0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5`, signoff commit `68157d292c44586f256fe5168ac478e9e103739d`, private signed receipt/coverage bytes and current commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60`; repository commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60` plus pre-decision input bundle canonical digest `3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670`; no network download or dependency installation.
- harness/fixture identity: `historical_revalidate.py` harness `<pending-not-executed>`; fixture=read-only git object snapshot plus copied private evidence digest manifest `<pending-not-executed>`.
- scratch root: `v29/.scratch/fb-batch1-2026-12-15/hist-reval/`（当前不得存在；仅在 activation 后创建，mode 0700）
- report path: raw `v29/.scratch/fb-batch1-2026-12-15/reports/hist-reval-raw-evidence.json`；public-safe `docs/reviews/v29-fb-hist-reval-report-2026-12-15.md`（均为未来输出，当前不存在）
- file operation matrix: R=approved input-bundle rows only; C=only the listed scratch root, exact harness/fixture bootstrap paths, raw evidence and public report; M=none; D=only the subscope-owned disposable scratch root after evidence capture; frozen contracts, SQL, migrations, receipt history and review artifacts are never modified.
- isolation/non-persistence: subscope-owned scratch only; no reuse across subscopes; no managed-target registration; process environment must strip provider keys and PG* connection variables; scratch is destroyed or released only after evidence capture.
- failure exit: any missing exact input/digest, non-empty or symlinked scratch root, unexpected write, network/provider/live-target requirement, or negative-control failure => stop immediately, preserve raw evidence, exit nonzero, mark subscope failed/not_validated.
- evidence retention: raw evidence stays private mode 0700/0600 under the scratch report root; public report contains only status, counts, digests, tool/input identity and failure class; no secrets, DSN, prompt/content/reasoning, artifact bytes or business rows.
- prohibitions: no external network, no real provider, no live managed/persistent/manual/production target connection, no production write, no existing-object destructive cleanup, no reference SQL execution as migration, no version 6/7 target apply, no P1/P2/P4/P5/0006 implementation, no gate-pass claim; using current validator output as proof of historical authenticity or mutating historical evidence.

### MIG-DRYRUN — migration mechanism dry-run/negative tests

- status: **umbrella_authorized / not_activated / activation_pending_preconditions**
- exact scope: Within one local disposable PostgreSQL scratch only, exercise existing migration orchestrator/catalog/dependency/ledger fail-closed behavior: apply, replay, missing dependency, unknown version, digest mismatch, object without marker, marker without objects.
- tool/commit or input identity: current commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60`; existing versions 1–5 executable inputs registered in `v29/migrations.py`, `v29/cordis/schema_v1.sql`, `v29/exec/schema_v1.sql`; signed reference SQL remains non-executable input only; repository commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60` plus pre-decision input bundle canonical digest `3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670`; no network download or dependency installation.
- harness/fixture identity: `mig_dryrun_harness.py` plus synthetic test-only fixture migrations `<pending-not-executed>`; fixtures must not enter central catalog.
- scratch root: `v29/.scratch/fb-batch1-2026-12-15/mig-dryrun/`（当前不得存在；仅在 activation 后创建，mode 0700）
- report path: raw `v29/.scratch/fb-batch1-2026-12-15/reports/mig-dryrun-raw-evidence.json`；public-safe `docs/reviews/v29-fb-mig-dryrun-report-2026-12-15.md`（均为未来输出，当前不存在）
- file operation matrix: R=approved input-bundle rows only; C=only the listed scratch root, exact harness/fixture bootstrap paths, raw evidence and public report; M=none; D=only the subscope-owned disposable scratch root after evidence capture; frozen contracts, SQL, migrations, receipt history and review artifacts are never modified.
- isolation/non-persistence: subscope-owned scratch only; no reuse across subscopes; no managed-target registration; process environment must strip provider keys and PG* connection variables; scratch is destroyed or released only after evidence capture.
- failure exit: any missing exact input/digest, non-empty or symlinked scratch root, unexpected write, network/provider/live-target requirement, or negative-control failure => stop immediately, preserve raw evidence, exit nonzero, mark subscope failed/not_validated.
- evidence retention: raw evidence stays private mode 0700/0600 under the scratch report root; public report contains only status, counts, digests, tool/input identity and failure class; no secrets, DSN, prompt/content/reasoning, artifact bytes or business rows.
- prohibitions: no external network, no real provider, no live managed/persistent/manual/production target connection, no production write, no existing-object destructive cleanup, no reference SQL execution as migration, no version 6/7 target apply, no P1/P2/P4/P5/0006 implementation, no gate-pass claim; any managed/persistent/manual/production database, reference SQL execution, version 6/7 apply, central-catalog fixture registration or persistent scratch reuse.

### FV2-STATIC — foundation-v2 offline static verification

- status: **umbrella_authorized / not_activated / activation_pending_preconditions**
- exact scope: Validate future baseline manifest/profile/static lifecycle shape: multi-manifest parse, one-way digest direction, no manifest/receipt digest cycle, lineage/index inconsistency fail-closed.
- tool/commit or input identity: future foundation-v2 candidate artifacts `<pending-not-executed>` plus current input bundle; repository commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60` plus pre-decision input bundle canonical digest `3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670`; no network download or dependency installation.
- harness/fixture identity: `fv2_static_check.py` harness and synthetic malformed manifests `<pending-not-executed>`.
- scratch root: `v29/.scratch/fb-batch1-2026-12-15/fv2-static/`（当前不得存在；仅在 activation 后创建，mode 0700）
- report path: raw `v29/.scratch/fb-batch1-2026-12-15/reports/fv2-static-raw-evidence.json`；public-safe `docs/reviews/v29-fb-fv2-static-report-2026-12-15.md`（均为未来输出，当前不存在）
- file operation matrix: R=approved input-bundle rows only; C=only the listed scratch root, exact harness/fixture bootstrap paths, raw evidence and public report; M=none; D=only the subscope-owned disposable scratch root after evidence capture; frozen contracts, SQL, migrations, receipt history and review artifacts are never modified.
- isolation/non-persistence: subscope-owned scratch only; no reuse across subscopes; no managed-target registration; process environment must strip provider keys and PG* connection variables; scratch is destroyed or released only after evidence capture.
- failure exit: any missing exact input/digest, non-empty or symlinked scratch root, unexpected write, network/provider/live-target requirement, or negative-control failure => stop immediately, preserve raw evidence, exit nonzero, mark subscope failed/not_validated.
- evidence retention: raw evidence stays private mode 0700/0600 under the scratch report root; public report contains only status, counts, digests, tool/input identity and failure class; no secrets, DSN, prompt/content/reasoning, artifact bytes or business rows.
- prohibitions: no external network, no real provider, no live managed/persistent/manual/production target connection, no production write, no existing-object destructive cleanup, no reference SQL execution as migration, no version 6/7 target apply, no P1/P2/P4/P5/0006 implementation, no gate-pass claim; treating static validation as runtime evidence or gate credit.

### FV2-PROFILE — foundation-v2 evidence profile verification

- status: **umbrella_authorized / not_activated / activation_pending_preconditions**
- exact scope: Validate new schema id/version/domain/profile, wrong-schema/wrong-domain/wrong-profile negatives, and machine separation of historical_regression versus current_gate_credit.
- tool/commit or input identity: future foundation-v2 profile/schema artifacts `<pending-not-executed>`; repository commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60` plus pre-decision input bundle canonical digest `3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670`; no network download or dependency installation.
- harness/fixture identity: `fv2_profile_check.py` harness and synthetic positive/negative receipts `<pending-not-executed>`.
- scratch root: `v29/.scratch/fb-batch1-2026-12-15/fv2-profile/`（当前不得存在；仅在 activation 后创建，mode 0700）
- report path: raw `v29/.scratch/fb-batch1-2026-12-15/reports/fv2-profile-raw-evidence.json`；public-safe `docs/reviews/v29-fb-fv2-profile-report-2026-12-15.md`（均为未来输出，当前不存在）
- file operation matrix: R=approved input-bundle rows only; C=only the listed scratch root, exact harness/fixture bootstrap paths, raw evidence and public report; M=none; D=only the subscope-owned disposable scratch root after evidence capture; frozen contracts, SQL, migrations, receipt history and review artifacts are never modified.
- isolation/non-persistence: subscope-owned scratch only; no reuse across subscopes; no managed-target registration; process environment must strip provider keys and PG* connection variables; scratch is destroyed or released only after evidence capture.
- failure exit: any missing exact input/digest, non-empty or symlinked scratch root, unexpected write, network/provider/live-target requirement, or negative-control failure => stop immediately, preserve raw evidence, exit nonzero, mark subscope failed/not_validated.
- evidence retention: raw evidence stays private mode 0700/0600 under the scratch report root; public report contains only status, counts, digests, tool/input identity and failure class; no secrets, DSN, prompt/content/reasoning, artifact bytes or business rows.
- prohibitions: no external network, no real provider, no live managed/persistent/manual/production target connection, no production write, no existing-object destructive cleanup, no reference SQL execution as migration, no version 6/7 target apply, no P1/P2/P4/P5/0006 implementation, no gate-pass claim; reusing G1 v2/G1-R v3 schema or 5/8/35 partition as new credit.

### FV2-REGRESSION — foundation-v2 offline regression verification

- status: **umbrella_authorized / not_activated / activation_pending_preconditions**
- exact scope: Run only owner-activated offline regression slices needed by the future candidate; label G1 vectors as historical_regression credit=none.
- tool/commit or input identity: future exact candidate input `<pending-not-executed>`; current regression inputs listed in bundle; repository commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60` plus pre-decision input bundle canonical digest `3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670`; no network download or dependency installation.
- harness/fixture identity: `fv2_regression_harness.py` `<pending-not-executed>`; fixture=future candidate vector/regression manifest `<pending-not-executed>`.
- scratch root: `v29/.scratch/fb-batch1-2026-12-15/fv2-regression/`（当前不得存在；仅在 activation 后创建，mode 0700）
- report path: raw `v29/.scratch/fb-batch1-2026-12-15/reports/fv2-regression-raw-evidence.json`；public-safe `docs/reviews/v29-fb-fv2-regression-report-2026-12-15.md`（均为未来输出，当前不存在）
- file operation matrix: R=approved input-bundle rows only; C=only the listed scratch root, exact harness/fixture bootstrap paths, raw evidence and public report; M=none; D=only the subscope-owned disposable scratch root after evidence capture; frozen contracts, SQL, migrations, receipt history and review artifacts are never modified.
- isolation/non-persistence: subscope-owned scratch only; no reuse across subscopes; no managed-target registration; process environment must strip provider keys and PG* connection variables; scratch is destroyed or released only after evidence capture.
- failure exit: any missing exact input/digest, non-empty or symlinked scratch root, unexpected write, network/provider/live-target requirement, or negative-control failure => stop immediately, preserve raw evidence, exit nonzero, mark subscope failed/not_validated.
- evidence retention: raw evidence stays private mode 0700/0600 under the scratch report root; public report contains only status, counts, digests, tool/input identity and failure class; no secrets, DSN, prompt/content/reasoning, artifact bytes or business rows.
- prohibitions: no external network, no real provider, no live managed/persistent/manual/production target connection, no production write, no existing-object destructive cleanup, no reference SQL execution as migration, no version 6/7 target apply, no P1/P2/P4/P5/0006 implementation, no gate-pass claim; claiming G2+ credit, using production data, or expanding beyond approved exact regression slice.

### FV2-NONFILE — non-file artifact key verification

- status: **umbrella_authorized / not_activated / activation_pending_preconditions**
- exact scope: Independently recompute `v29/migrations.py#0005_runtime_projection` and `docs/reviews/v29-g1-conformance.md#section10-schema-text`; run missing, mismatch, substitution, duplicate/order and path-confusion negatives.
- tool/commit or input identity: current commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60` and signed historical companion git objects in the input bundle; repository commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60` plus pre-decision input bundle canonical digest `3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670`; no network download or dependency installation.
- harness/fixture identity: `nonfile_key_check.py` harness plus synthetic mutated in-memory cases `<pending-not-executed>`.
- scratch root: `v29/.scratch/fb-batch1-2026-12-15/fv2-nonfile/`（当前不得存在；仅在 activation 后创建，mode 0700）
- report path: raw `v29/.scratch/fb-batch1-2026-12-15/reports/fv2-nonfile-raw-evidence.json`；public-safe `docs/reviews/v29-fb-fv2-nonfile-report-2026-12-15.md`（均为未来输出，当前不存在）
- file operation matrix: R=approved input-bundle rows only; C=only the listed scratch root, exact harness/fixture bootstrap paths, raw evidence and public report; M=none; D=only the subscope-owned disposable scratch root after evidence capture; frozen contracts, SQL, migrations, receipt history and review artifacts are never modified.
- isolation/non-persistence: subscope-owned scratch only; no reuse across subscopes; no managed-target registration; process environment must strip provider keys and PG* connection variables; scratch is destroyed or released only after evidence capture.
- failure exit: any missing exact input/digest, non-empty or symlinked scratch root, unexpected write, network/provider/live-target requirement, or negative-control failure => stop immediately, preserve raw evidence, exit nonzero, mark subscope failed/not_validated.
- evidence retention: raw evidence stays private mode 0700/0600 under the scratch report root; public report contains only status, counts, digests, tool/input identity and failure class; no secrets, DSN, prompt/content/reasoning, artifact bytes or business rows.
- prohibitions: no external network, no real provider, no live managed/persistent/manual/production target connection, no production write, no existing-object destructive cleanup, no reference SQL execution as migration, no version 6/7 target apply, no P1/P2/P4/P5/0006 implementation, no gate-pass claim; using ordinary file SHA256 as a substitute for embedded/section bytes.

### G1R-SCOPE — G1-R scope matrix verification

- status: **umbrella_authorized / not_activated / activation_pending_preconditions**
- exact scope: Check every inclusion/exclusion row of the G1-R scope matrix against exact current bytes; confirm excluded schema/business/runtime/Wasm/production items remain out of scope.
- tool/commit or input identity: current commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60` and G1-R matrix/review rows in the input bundle; repository commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60` plus pre-decision input bundle canonical digest `3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670`; no network download or dependency installation.
- harness/fixture identity: `g1r_scope_check.py` harness `<pending-not-executed>`; fixture=scope matrix extraction `<pending-not-executed>`.
- scratch root: `v29/.scratch/fb-batch1-2026-12-15/g1r-scope/`（当前不得存在；仅在 activation 后创建，mode 0700）
- report path: raw `v29/.scratch/fb-batch1-2026-12-15/reports/g1r-scope-raw-evidence.json`；public-safe `docs/reviews/v29-fb-g1r-scope-report-2026-12-15.md`（均为未来输出，当前不存在）
- file operation matrix: R=approved input-bundle rows only; C=only the listed scratch root, exact harness/fixture bootstrap paths, raw evidence and public report; M=none; D=only the subscope-owned disposable scratch root after evidence capture; frozen contracts, SQL, migrations, receipt history and review artifacts are never modified.
- isolation/non-persistence: subscope-owned scratch only; no reuse across subscopes; no managed-target registration; process environment must strip provider keys and PG* connection variables; scratch is destroyed or released only after evidence capture.
- failure exit: any missing exact input/digest, non-empty or symlinked scratch root, unexpected write, network/provider/live-target requirement, or negative-control failure => stop immediately, preserve raw evidence, exit nonzero, mark subscope failed/not_validated.
- evidence retention: raw evidence stays private mode 0700/0600 under the scratch report root; public report contains only status, counts, digests, tool/input identity and failure class; no secrets, DSN, prompt/content/reasoning, artifact bytes or business rows.
- prohibitions: no external network, no real provider, no live managed/persistent/manual/production target connection, no production write, no existing-object destructive cleanup, no reference SQL execution as migration, no version 6/7 target apply, no P1/P2/P4/P5/0006 implementation, no gate-pass claim; turning candidate review into owner signoff or G2 implementation authorization.

### G1R-RUNNER — G1-R frozen runner verification

- status: **umbrella_authorized / not_activated / activation_pending_preconditions**
- exact scope: Verify frozen G1 runner profile and closed-vector behavior as historical regression only; live sparse registry must not alter signed five-vector view.
- tool/commit or input identity: current commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60`, `v29/g1_vector_runner.py`, `v29/tests/test_g1_vector_runner.py`, vector artifacts in bundle; repository commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60` plus pre-decision input bundle canonical digest `3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670`; no network download or dependency installation.
- harness/fixture identity: `g1r_runner_harness.py` `<pending-not-executed>`; fixture=existing closed vectors plus synthetic registry perturbations `<pending-not-executed>`.
- scratch root: `v29/.scratch/fb-batch1-2026-12-15/g1r-runner/`（当前不得存在；仅在 activation 后创建，mode 0700）
- report path: raw `v29/.scratch/fb-batch1-2026-12-15/reports/g1r-runner-raw-evidence.json`；public-safe `docs/reviews/v29-fb-g1r-runner-report-2026-12-15.md`（均为未来输出，当前不存在）
- file operation matrix: R=approved input-bundle rows only; C=only the listed scratch root, exact harness/fixture bootstrap paths, raw evidence and public report; M=none; D=only the subscope-owned disposable scratch root after evidence capture; frozen contracts, SQL, migrations, receipt history and review artifacts are never modified.
- isolation/non-persistence: subscope-owned scratch only; no reuse across subscopes; no managed-target registration; process environment must strip provider keys and PG* connection variables; scratch is destroyed or released only after evidence capture.
- failure exit: any missing exact input/digest, non-empty or symlinked scratch root, unexpected write, network/provider/live-target requirement, or negative-control failure => stop immediately, preserve raw evidence, exit nonzero, mark subscope failed/not_validated.
- evidence retention: raw evidence stays private mode 0700/0600 under the scratch report root; public report contains only status, counts, digests, tool/input identity and failure class; no secrets, DSN, prompt/content/reasoning, artifact bytes or business rows.
- prohibitions: no external network, no real provider, no live managed/persistent/manual/production target connection, no production write, no existing-object destructive cleanup, no reference SQL execution as migration, no version 6/7 target apply, no P1/P2/P4/P5/0006 implementation, no gate-pass claim; counting results as foundation-v2/G2+ gate credit.

### G1R-SESSION — G1-R session profile verification

- status: **umbrella_authorized / not_activated / activation_pending_preconditions**
- exact scope: Verify session test profile separation: default inert G1 shape and `--profile g1-r` structural checks without direct DB/network/provider.
- tool/commit or input identity: current commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60` and `v29/tests/test_session.py` input row; repository commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60` plus pre-decision input bundle canonical digest `3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670`; no network download or dependency installation.
- harness/fixture identity: `g1r_session_harness.py` `<pending-not-executed>`; fixture=structural session cases `<pending-not-executed>`.
- scratch root: `v29/.scratch/fb-batch1-2026-12-15/g1r-session/`（当前不得存在；仅在 activation 后创建，mode 0700）
- report path: raw `v29/.scratch/fb-batch1-2026-12-15/reports/g1r-session-raw-evidence.json`；public-safe `docs/reviews/v29-fb-g1r-session-report-2026-12-15.md`（均为未来输出，当前不存在）
- file operation matrix: R=approved input-bundle rows only; C=only the listed scratch root, exact harness/fixture bootstrap paths, raw evidence and public report; M=none; D=only the subscope-owned disposable scratch root after evidence capture; frozen contracts, SQL, migrations, receipt history and review artifacts are never modified.
- isolation/non-persistence: subscope-owned scratch only; no reuse across subscopes; no managed-target registration; process environment must strip provider keys and PG* connection variables; scratch is destroyed or released only after evidence capture.
- failure exit: any missing exact input/digest, non-empty or symlinked scratch root, unexpected write, network/provider/live-target requirement, or negative-control failure => stop immediately, preserve raw evidence, exit nonzero, mark subscope failed/not_validated.
- evidence retention: raw evidence stays private mode 0700/0600 under the scratch report root; public report contains only status, counts, digests, tool/input identity and failure class; no secrets, DSN, prompt/content/reasoning, artifact bytes or business rows.
- prohibitions: no external network, no real provider, no live managed/persistent/manual/production target connection, no production write, no existing-object destructive cleanup, no reference SQL execution as migration, no version 6/7 target apply, no P1/P2/P4/P5/0006 implementation, no gate-pass claim; claiming G4 runtime implementation or using real provider/network.

### W1-ABI — W1-ABI offline synthetic spike

- status: **umbrella_authorized / not_activated / activation_pending_preconditions**
- exact scope: Prepared S1–S6 spike envelope only: sync HostWithStore pipeline, host pre-injection, borrow reentry, cross-language bindings, resource abuse matrix, InstancePre statelessness. Execute only offline synthetic probes with locally available locked tools.
- tool/commit or input identity: P3 draft input row plus local tool inventory captured at activation `<pending-not-executed>`; no download; repository commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60` plus pre-decision input bundle canonical digest `3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670`; no network download or dependency installation.
- harness/fixture identity: `w1_abi_spike_harness.py` and synthetic guest/host fixtures `<pending-not-executed>`.
- scratch root: `v29/.scratch/fb-batch1-2026-12-15/w1-abi/`（当前不得存在；仅在 activation 后创建，mode 0700）
- report path: raw `v29/.scratch/fb-batch1-2026-12-15/reports/w1-abi-raw-evidence.json`；public-safe `docs/reviews/v29-fb-w1-abi-report-2026-12-15.md`（均为未来输出，当前不存在）
- file operation matrix: R=approved input-bundle rows only; C=only the listed scratch root, exact harness/fixture bootstrap paths, raw evidence and public report; M=none; D=only the subscope-owned disposable scratch root after evidence capture; frozen contracts, SQL, migrations, receipt history and review artifacts are never modified.
- isolation/non-persistence: subscope-owned scratch only; no reuse across subscopes; no managed-target registration; process environment must strip provider keys and PG* connection variables; scratch is destroyed or released only after evidence capture.
- failure exit: any missing exact input/digest, non-empty or symlinked scratch root, unexpected write, network/provider/live-target requirement, or negative-control failure => stop immediately, preserve raw evidence, exit nonzero, mark subscope failed/not_validated.
- evidence retention: raw evidence stays private mode 0700/0600 under the scratch report root; public report contains only status, counts, digests, tool/input identity and failure class; no secrets, DSN, prompt/content/reasoning, artifact bytes or business rows.
- prohibitions: no external network, no real provider, no live managed/persistent/manual/production target connection, no production write, no existing-object destructive cleanup, no reference SQL execution as migration, no version 6/7 target apply, no P1/P2/P4/P5/0006 implementation, no gate-pass claim; ABI freeze, implementation, network setup, or treating favorable S6 as permission to share InstancePre.

### DIG-SECTION — DIG-SECTION synthetic spike

- status: **umbrella_authorized / not_activated / activation_pending_preconditions**
- exact scope: Validate proposed section-digest encoding behavior on synthetic positive/tamper/recomputation corpora; establish only locked-version reproducibility evidence.
- tool/commit or input identity: P4 draft input row and synthetic corpus `<pending-not-executed>`; repository commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60` plus pre-decision input bundle canonical digest `3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670`; no network download or dependency installation.
- harness/fixture identity: `dig_section_harness.py` plus generated corpus `<pending-not-executed>`.
- scratch root: `v29/.scratch/fb-batch1-2026-12-15/dig-section/`（当前不得存在；仅在 activation 后创建，mode 0700）
- report path: raw `v29/.scratch/fb-batch1-2026-12-15/reports/dig-section-raw-evidence.json`；public-safe `docs/reviews/v29-fb-dig-section-report-2026-12-15.md`（均为未来输出，当前不存在）
- file operation matrix: R=approved input-bundle rows only; C=only the listed scratch root, exact harness/fixture bootstrap paths, raw evidence and public report; M=none; D=only the subscope-owned disposable scratch root after evidence capture; frozen contracts, SQL, migrations, receipt history and review artifacts are never modified.
- isolation/non-persistence: subscope-owned scratch only; no reuse across subscopes; no managed-target registration; process environment must strip provider keys and PG* connection variables; scratch is destroyed or released only after evidence capture.
- failure exit: any missing exact input/digest, non-empty or symlinked scratch root, unexpected write, network/provider/live-target requirement, or negative-control failure => stop immediately, preserve raw evidence, exit nonzero, mark subscope failed/not_validated.
- evidence retention: raw evidence stays private mode 0700/0600 under the scratch report root; public report contains only status, counts, digests, tool/input identity and failure class; no secrets, DSN, prompt/content/reasoning, artifact bytes or business rows.
- prohibitions: no external network, no real provider, no live managed/persistent/manual/production target connection, no production write, no existing-object destructive cleanup, no reference SQL execution as migration, no version 6/7 target apply, no P1/P2/P4/P5/0006 implementation, no gate-pass claim; freezing algorithm, applying admission DDL, or assuming cross-version stability.

### DIG-SURFACE — DIG-SURFACE synthetic spike

- status: **umbrella_authorized / not_activated / activation_pending_preconditions**
- exact scope: Validate proposed normalized surface-digest representation with resolved type/resource corpus, tool-version matrix and non-recomputable negatives.
- tool/commit or input identity: P4 draft input row and synthetic corpus `<pending-not-executed>`; repository commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60` plus pre-decision input bundle canonical digest `3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670`; no network download or dependency installation.
- harness/fixture identity: `dig_surface_harness.py` plus generated corpus `<pending-not-executed>`.
- scratch root: `v29/.scratch/fb-batch1-2026-12-15/dig-surface/`（当前不得存在；仅在 activation 后创建，mode 0700）
- report path: raw `v29/.scratch/fb-batch1-2026-12-15/reports/dig-surface-raw-evidence.json`；public-safe `docs/reviews/v29-fb-dig-surface-report-2026-12-15.md`（均为未来输出，当前不存在）
- file operation matrix: R=approved input-bundle rows only; C=only the listed scratch root, exact harness/fixture bootstrap paths, raw evidence and public report; M=none; D=only the subscope-owned disposable scratch root after evidence capture; frozen contracts, SQL, migrations, receipt history and review artifacts are never modified.
- isolation/non-persistence: subscope-owned scratch only; no reuse across subscopes; no managed-target registration; process environment must strip provider keys and PG* connection variables; scratch is destroyed or released only after evidence capture.
- failure exit: any missing exact input/digest, non-empty or symlinked scratch root, unexpected write, network/provider/live-target requirement, or negative-control failure => stop immediately, preserve raw evidence, exit nonzero, mark subscope failed/not_validated.
- evidence retention: raw evidence stays private mode 0700/0600 under the scratch report root; public report contains only status, counts, digests, tool/input identity and failure class; no secrets, DSN, prompt/content/reasoning, artifact bytes or business rows.
- prohibitions: no external network, no real provider, no live managed/persistent/manual/production target connection, no production write, no existing-object destructive cleanup, no reference SQL execution as migration, no version 6/7 target apply, no P1/P2/P4/P5/0006 implementation, no gate-pass claim; freezing algorithm or using unverified digest in approval/load trust chain.

### CBOR-GOLDEN — CBOR-GOLDEN synthetic spike

- status: **umbrella_authorized / not_activated / activation_pending_preconditions**
- exact scope: Validate future CBOR profile corpus: integer, key order, indefinite, duplicate, UTF-8, float, NaN, -0, tag, bignum and unknown-field positive/negative cases.
- tool/commit or input identity: P1/P4 draft input rows and synthetic golden corpus `<pending-not-executed>`; repository commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60` plus pre-decision input bundle canonical digest `3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670`; no network download or dependency installation.
- harness/fixture identity: `cbor_golden_harness.py` plus generated golden corpus `<pending-not-executed>`.
- scratch root: `v29/.scratch/fb-batch1-2026-12-15/cbor-golden/`（当前不得存在；仅在 activation 后创建，mode 0700）
- report path: raw `v29/.scratch/fb-batch1-2026-12-15/reports/cbor-golden-raw-evidence.json`；public-safe `docs/reviews/v29-fb-cbor-golden-report-2026-12-15.md`（均为未来输出，当前不存在）
- file operation matrix: R=approved input-bundle rows only; C=only the listed scratch root, exact harness/fixture bootstrap paths, raw evidence and public report; M=none; D=only the subscope-owned disposable scratch root after evidence capture; frozen contracts, SQL, migrations, receipt history and review artifacts are never modified.
- isolation/non-persistence: subscope-owned scratch only; no reuse across subscopes; no managed-target registration; process environment must strip provider keys and PG* connection variables; scratch is destroyed or released only after evidence capture.
- failure exit: any missing exact input/digest, non-empty or symlinked scratch root, unexpected write, network/provider/live-target requirement, or negative-control failure => stop immediately, preserve raw evidence, exit nonzero, mark subscope failed/not_validated.
- evidence retention: raw evidence stays private mode 0700/0600 under the scratch report root; public report contains only status, counts, digests, tool/input identity and failure class; no secrets, DSN, prompt/content/reasoning, artifact bytes or business rows.
- prohibitions: no external network, no real provider, no live managed/persistent/manual/production target connection, no production write, no existing-object destructive cleanup, no reference SQL execution as migration, no version 6/7 target apply, no P1/P2/P4/P5/0006 implementation, no gate-pass claim; freezing `v29-cbor-profile-v1` or treating guest raw bytes as canonical digest input.


## 5. 统一停止规则

任一子项如果发现计划外写、输入 digest mismatch、scratch root 非空/复用、live/network/provider 需求、或需要创建尚未激活的 harness/fixture，必须停止并保持 `not_executed` 或 `failed/not_validated`；不得为了完成报告而降低范围、补跑未授权动作或把 partial evidence 写成 pass。
