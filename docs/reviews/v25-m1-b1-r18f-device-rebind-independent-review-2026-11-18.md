# v25 M1/B1 r18f device-only rebind + FULL1 lane — independent review

Date: 2026-11-18 (Asia/Shanghai).
Worktree: `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`
Branch / HEAD: `v25/m1-b1-closeout-2026-11-15` / `324ca7396b7f72ce5de8555766162bed618a630f` (independently read).

**Static verdict: PASS. Host prelaunch verdict: PASS at the measured time. Blocking findings: none.**

r18e review 的设备和空间两个 blocker，在本次 r18f device-only rebind 与当前 host 样本中均已解除。此结论仅覆盖冻结 source 下的新环境绑定、封包一致性和 prelaunch 条件；不构成 FULL1、R4 suite、B1 acceptance 或 M1 completion。空间和进程条件必须在实际运行前 fresh check。

本次先读 r18e independent review，再读 r18f investigation、两版 qualification helper、builder、实际 PREPARE/validator 和 private launcher，并独立执行只读核验。没有执行 PREPARE、FULL1、launcher、真实 provider/PG、git write、source/package/qualification 修改，也没有重跑长 source qualification tests。唯一新写入工件是本报告。`prepare_executed=false; full1_executed=false; business_acceptance=false; b1_acceptance=false; m1_complete=false`。

## 1. 冻结 source 与资格边界 — PASS

独立读取全部 752 个 source rows 对应文件，逐项重算 size/SHA-256，再 canonicalize rows 重算 aggregate：

`6c7f57a782131b0538b458f36f17ad51ce089236f55a6a9361a7190fcb42cd2e`

全部匹配。新 `CANDIDATE-SOURCE.json` 与 r18d source qualification 的文件逐字节相同；formal capture 的 source rows 也相同。冻结 regression SHA-256 为：

`7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`

新 Q 为 `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r18f-device-refresh-01/qualification`。其 qualification 明确是 device/environment refresh，source_delta 三个集合为空，保留 previous source qualification，且 independent/root/B1 acceptance、M1 complete、prepare/launch flags 均为 false。candidate 的当前 qualification/source 路径改为新 Q，旧 source qualification 历史 pins 仍保留，未冒充新的源码或业务验收。

沿用旧 R4 receipt 合理，但仅限其原始 `EXACT_NAMED_FUNCTION_REBIND_ONLY_NOT_R4_SUITE_OR_B1_ACCEPTANCE` 范围：source aggregate、regression 和对应 source bytes 未变，receipt 的历史 formal qualification 哈希仍指旧事实；当前设备资格由新 Q 单独承担。本次未将旧 receipt 的 `external_qualified` 解释为新设备验收，也未声称重新运行 R4 suite。

## 2. Device-only transition、实际 binding 与失败尝试 — PASS

独立结构比较旧 external declaration 与新文件：只把顶层 `current_device` 和全部 4,341 个 `current.device` 从 16777229 改为 16777231，即可精确还原旧文档。其余字段没有差异。schema baseline `previous_device=16777226` 保持原值；新 transition receipt 另行记录 intervening device 16777229，未改写历史。

独立使用现有 `_binding_observe` 对全部 current rows 执行验证，包括所有 file bytes、typed metadata、xattrs 和读前后稳定性检查：

- 4,341 rows；3,704 file-row occurrences；637 directory-row occurrences。
- 全部文件行读取量 3,463,225,679 B；包含重复路径行，不应表述为 unique files。
- 另实际调用现有 `external_identity(..., external_binding=新 pin)`，其结果与新 sealed `FORMAL-EXTERNAL-IDENTITY-R18F.json` 完全相等，覆盖 8 packages 的 exact sets、archive/manifest/restore chain 和原 readset 规则。

因此这不是只改数字或跳过约束。现有 `_binding_rows`、`_binding_observe`、`b1_restored_exact_set` 等源代码谓词未修改。

`CAPTURE-EXECUTION.json` 的 script pin 与磁盘匹配；实际保留的 `CAPTURE-R18D.py` 明确调用 `B1Inputs.capture()` 和 `inputs.check()`，以新 external/closure pins、venv Python `-I -B` 执行。记录为 exit 0、stderr 空、`check_completed=true`，source aggregate 正确，binding_scope 为 1,443 transition files / 2,898 epoch rows / 8 packages / current_device 16777231。本次核验该既有执行证据，并独立复现 external predicates，没有执行会写 capture 文件的原脚本。

首轮失败记录、原 `QUALIFY-R18F-ATTEMPT01.py` 和五个 partial outputs 保留。两版 helper 的实际差异仅为：限定可续接的未封存目录集合、已有文件必须 bytes/mode 相等才复用、diskutil 参数改用实际挂载点。所有前置 rechecks 仍执行；没有以失败记录冒充成功。新 qualification seal 自排除且覆盖其余 13/13 文件，包含失败记录；全部 size/SHA/mode 验证通过。

## 3. Python、prepared cache、tools 与 reserve — PASS

新旧 Python closure 文档逐字节相同（21,916 B，SHA-256 `6b6ffa824d29d405893db612c33dd883e87ea7986e3ff6f57756992005ab5a03`），只有引用路径改变。closure 内文件 pins 均实际核验通过。

**非阻塞计数说明 N01：** 本次直接读取的 closure `files` 是 **112** 条，formal capture 的 full-entry files 也为 112；题设/交接中的“19 inputs”不能作为该 closure 文件数。本结论按实际 sealed 文件及旧文件的 byte equality 判定，不依赖 19 的计数。

独立运行只读 `cache_inventory`、`DependencySources.verify` 和 index `tree_identity`：125 packages / 7,997 dependency files；完整 cache record 与新 recheck 及旧 r18d PREPARE 的 `PREPARED-CACHE-BEFORE.json` 相等。没有安装、清理、构建或网络访问。9 个 tools 的 previous/current 除 device 外完全相同；当前实际 `file_record` 也逐项匹配新 current records。

独立 diskutil 查询实际 `/System/Volumes/Data`：APFS；VolumeUUID `D2FF7F10-4765-4C24-9445-3CB06D3D45C3`；device block 4096 B；挂载点与 worktree 的 `st_dev=16777231` 相等。

对 reserve admission 在 relane/pin 刷新后做结构比较，唯一新增字段为 `device_rebind`。原 source、writer paths、capture/forward modules、拓扑和所有数值均保留：23 writers；`R_unmaterialized=2,478,190,592` B；payload 168,787,968 B + metadata 2,309,402,624 B；`delta_R=0`；baseline 6 GiB 仍排除。APFS/device 更换没有被用来降低 reserve 或更改写入路径。

## 4. Seal、递归 pins、manifest 与 lane delta — PASS

L 为 `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r18f-full1-release-01/lanes/full1`。以下 SHA-256 均独立读取重算：

| 工件 | SHA-256 |
| --- | --- |
| SEAL-R18F.json | `308fbec7bf14073ddf8da0f4fb03df2ad53565d960895ca0dcc815015076c3d1` |
| LITERAL-SPEC.json | `12bf47bc625ce445dd96a56a7ed5e30643687e2fc9f07ec8ab52d2af2fef3348` |
| UPSTREAM-INPUTS.json | `e6349b65ad9c7cd35bd851e91766c4ad07f5e0746f564475e3bd1743c371ba83` |
| ROOT-OWNED-VALIDATION.py | `f162d7343e2581e5f8bb9f9b892e5d50376ffc6af8b1b6edca44e04cef07b253` |
| QUALIFICATION-REBIND-R18F.json | `1c24201f9197199c042937cedb589609526ea7e5760095e595ee01f956b56f32` |

- 新 release seal 的 16/16 members 与实际非-seal 文件集合精确相等，size/SHA/mode 全部匹配。
- 独立遍历 release 全部 JSON：**291 pin occurrences / 173 unique pinned paths**，0 missing、0 size/SHA/mode mismatch。
- manifest 保持 26/26 结构：14 r5-static-v3、6 r18f lane、6 r17i inputs。
- 对全部 12 个 lane JSON 做 relane、external/closure remap 和相应 pin 刷新后的逐值比较，剩余变化仅为声明的新 status/retry authority/reason、device_refresh、candidate 的新 source/qualification、reserve device_rebind、carrier label、manifest hash 和 argv 内相应哈希。无额外 budget、业务参数或历史 source 变化。
- PREPARE 与 r18e 的代码差异仅为旧单一 device literal 断言替换为 pinned qualification/transition/reserve join；validator 除同一 guard 替换外，仅修改 spec pin。两份代码语法解析通过。
- 从磁盘上的两份实际代码截取 `_device_qualification` 到原 reserve 数值检查前的 guard，注入仅只读 pin verifier 后分别 exec，均 PASS。保留 source/external/closure pin join、nondevice_changes=0、xattrs、APFS、delta_R=0、reserve equality 和实际 ROOT.st_dev 检查；原 reserve 数值与后续所有运行检查未删改。

独立调用现有 `full_entry_argv` / `worker_entry_argv`，精确再现新 outer/worker argv。external path/size/hash 和 closure path/size/hash 均为新 Q；owner 14-key environment、worker 15-key environment，后者仅多新 guardian root。instantiate 的 argv/actual_argv tail 均为新 lane、当前 carrier SHA 和当前 upstream SHA。

## 5. Host prelaunch、旧证据与 detached launcher — PASS

最终空间样本：**2026-11-18 20:51:27 +08:00**。

| 条件 | 实测/门槛 | 结果 |
| --- | --- | --- |
| ROOT / Data mount device | 16777231 / 16777231 | PASS |
| Raw free | 17,777,905,664 B | PASS |
| Reserve | 2,478,190,592 B | 未变 |
| Reserve-adjusted free | 15,299,715,072 B | PASS |
| Adjusted start gate | 13,958,643,712 B | 未变 |
| Combined raw start requirement | 16,436,834,304 B | 未变 |
| Margin | 1,341,071,360 B | PASS |

实际 ps 检查未发现原 guard 所列被禁止的 PG/build 进程；原 sandbox-exec deny-network `/usr/bin/true` 能力检查 exit 0，stdout/stderr 均空。新 lane 不存在 run-01、preflight-01、ROOT-RELEASE、launch.log 或 carrier-01；owner-home/cache/config/data 空且 mode 0700。上述结果是有时效的 host 样本，运行前仍必须 fresh check。

r18e seal 16/16 与实际成员集合仍相等，r18d seal 16/16 也均匹配；另重核 r18e delta 的全部 7 个 pin occurrences（含旧 consumed evidence），全部匹配。未改写旧 evidence。本次不重新审判旧 run；沿用已读 r18e review 和保留事实：真正 consumed retry 为 `r18d-full1-release-01/run-01`，parent-loss abort 不等于 gate failure；两条 cargo 101 是 expected negative checks，不是 cancellation。r18e 仍未 PREPARE，不能写成 consumed parent。

private `prompt-exports/v25-r18f-build-20261118-01/LAUNCH-DETACHED.py` 与实际 r18e private launcher diff **恰好三处**：lane path、validator SHA、spec SHA。静态核验通过：

- 要求新 ROOT-RELEASE 的实际 SHA，检查新 spec/validator pins、fresh run scope 和唯一 preflight-01。
- `env=spec.environment`（exact 14 keys），`cwd=ROOT`、`start_new_session=True`、`close_fds=True`、stdin DEVNULL。
- stdout/stderr 共用 fresh `O_EXCL|O_NOFOLLOW`、0600 launch.log；intent/receipt 也采用 fresh exclusive 文件。
- `Popen` 后没有 wait/communicate；新 session 是该 parent-loss retry 的托管机制，不是业务通过证据。

该脚本在封包外，未修改 source 或 sealed package；本次没有执行它，也没有用新 probe 启动任何 detached process。

## 6. 后续执行契约与 blocker 清单

**静态 blocker：无。当前 host prelaunch blocker：无。** r18e B01（旧设备契约）由实际资格重核与 pinned guard join 解除；B02（reserve 后空间不足）在上述新样本中解除。

后续实际执行仍须满足：fresh process/device/free-space 检查；PREPARE 使用指定 venv、repo cwd、umask 077，并传 `--root-inputs-sha256 e6349b65ad9c7cd35bd851e91766c4ad07f5e0746f564475e3bd1743c371ba83`。不得缺参试跑（PREPARE 会先创建 preflight 目录）。PREPARE 成功后重新独立核对新 ROOT-RELEASE SHA，再将该实际值传给已核验 private launcher；不得沿用 r18d/r18e release hash。若 fresh 条件不满足，即为新的 prelaunch blocker，不能以本报告覆盖。

本报告仅给出静态与 host prelaunch PASS。PREPARE、FULL1、业务验收和完成状态均未发生。
