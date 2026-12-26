# v25 M1/B1 r18g — next-session restart prompt

下面内容可直接粘贴到新 session：

```text
继续 v25 M1/B1 closeout。工作树：
/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d
分支：v25/m1-b1-closeout-2026-11-15
HEAD：324ca7396b7f72ce5de8555766162bed618a630f

先读：
1. docs/reviews/v25-m1-b1-r18g-prefix-launch-checkpoint-2026-11-19.md
2. docs/investigations/v25-m1-b1-r18g-prefix-terminal-binder-refusal-2026-11-20.md
3. docs/reviews/v25-m1-b1-r18g-resume-prompt-2026-11-19.md（历史背景；其中旧的“未启动”状态已过时）
4. prompt-exports/v25-r18g-e11-rss4-build-20261119-01/POSTTERMINAL-CANONICAL-COMPLETION-REVIEW-01.md
5. prompt-exports/v25-r18g-e11-rss4-build-20261119-01/POSTTERMINAL-INDEPENDENT-ADJUDICATION-CHECKLIST-01.md
6. prompt-exports/v25-r18g-e11-rss4-build-20261119-01/FULL1-ADMISSION-CORRECTION-HANDOFF-01.md
7. prompt-exports/v25-r18g-e11-rss4-build-20261119-01/FULL1-ROOT-RESERVE-FORWARD-ADOPTION-DRAFT-01.json
8. prompt-exports/v25-r18g-e11-rss4-build-20261119-01/FULL1-DETACHED-OUTPUT-ACCOUNTING-DRAFT-01.json

固定输入：
- source：753 files，aggregate 9b0680dd6f2270e04bac869a6b14114b3c98e097e01dbf856f725e7ed7c91b15
- v25/harness/m1_b1_regression.py 必须保持 SHA 7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8
- 当前设备输入已接受：device16777229；root receipt SHA 1e1ff71e5cbead254e4925cc493fe74f7a5554d1d70a7a9db46377714d837a38
- source acceptance SHA bc8618665e69f4dc674ddd5ff319af0372f9b43f8440556f03be099cd8913b3c
- approved Python：/Users/wxl/Projects/pg-agent/.venv/bin/python，所有 gate 使用 -I -B
- 已批准 E11 owned/inner RSS 2→4 GiB；不得降低任何其他 guard

当前事实：
- r18g PREFIX_ONLY 已实际结束：outer/owner exit 2，reason b1_a2_memory_prefix_stop；278 nested owner 全部完成，cleanup errors 空，all_registered_gone=true，PG_owner=RETURNED_UNUSED。
- 这只是诊断退出，不是 B1 PASS。
- 新 postterminal dispatch 已生成：B/POSTTERMINAL-DISPATCH-R18G-01.json，SHA 7c0250c841e2f77175d94840301b0f7b410d1963430deabd32490aedbb8b16fd。
- binder V1 实际执行并 exit 2：REFUSED_NOT_ACCEPTANCE / ReaderError / json_canonical:owner/completion.json；binder stderr SHA a6fb99c7ceaded6a9d697575701ad7dfe25c828c68eecde2d62638e6d61c5113。
- 无 binding bundle，无 resource audit 输出；resource V2 尚未执行。
- 独立 review 已确认根因：ROOT-OWNED-VALIDATION.py:190–191 使用 indent=2 写 pretty JSON；pinned prefix-reader-r18g.py:232 要求 canonical JSON + final newline。不能原位重写 r18g RUN 证据。
- B1=UNVERIFIED，M1=INCOMPLETE，FULL1 尚未启动。
- 两份 FULL1 reserve/accounting 草案只是候选，全部 accepted/root/production/B1/M1 flags=false，不能作为 receipt。
- 当前剩余空间最近约 9.5 GB；FULL1 proposed F=16437383168 B，容量不足时必须停，不得删未授权 Chrome cache、不得降低 F。

必须遵守：
- 保留 r18g 全部 RUN、dispatch、binder refusal 和旧版本；不得重写、重跑或把 diagnostic exit2 当 PASS。
- 不得改 m1_b1_regression.py，不得 git add -A，不得 force push。
- 不得在 gate 中打开真实 provider/PG。
- 不得删除源码、fixture、历史 archive 或未获批准的外部 Chrome cache。
- 所有长时间运行必须 setsid/DEVNULL 脱离前台；不要在前台工具调用中等待 owner。
- 任何 producer 修复先给出文件/行号证据和方案，再做新版本；保留旧版本和失败证据，不能修改已 pin 的 r18g producer/RUN。

继续顺序：
1. 先只读核对上述证据、当前 git status、device/source pins 和实际 free space；确认 r18g RUN 已 quiescent。
2. 针对 canonical mismatch 调查 producer 与 reader 的原始契约。若确认要修，创建新的版本化 producer/validator（不得原位改旧版本），做窄范围控制：canonical completion、failure paths、terminal ordering、hash/source pins、无 post-publication IO；让 pair agent 做独立 review。若不能证明修复安全，停在报告和方案。
3. 用新的 qualified prefix lane（campaign_retry_of=r18g.../run-01，原因写 producer canonical-output/schema refusal）重出 seal/delta、independent review、root release；不要复用已消耗 run。
4. 只有新 lane 的 PREPARE 一次成功后，使用 setsid + DEVNULL 启动新 PREFIX_ONLY；立即返回，轮询 heartbeat/outer-result/launcher-failure/completion，不前台等待。
5. 新 prefix 结束后，按 checklist 完整执行原 reader、binder V1 和 resource auditor V2；schema exit3、supplemental PASS、resource PASS 都只能作为分项结果，不能直接称 B1 PASS。完成 independent prefix audit 和 root predecessor receipt，保留所有失败证据。
6. 只有 prefix predecessor receipt、独立/root forward-reserve adoption 和容量 F 足够后，才继续 FULL1：使用已 review 的 FULL1 renderer V5/signer V4/helper V3，生成 fresh final render，独立 final-package review，按 candidate→lane→manifest→upstream DAG 签署；再一次 PREPARE 和 detached FULL1 launch。
7. FULL1/FULL2 validator、独立验收、closure docs 全部通过后，才按 AGENTS.md 逐路径 commit/push。当前不要提交。

结束本 session 时，如果仍未完成，必须留下新的 restart prompt，明确实际状态、最新 pins、未完成 gate 和下一步；不得把“工具通过”写成 B1/M1 完成。
```

## Current durable references

- Prefix refusal investigation: `docs/investigations/v25-m1-b1-r18g-prefix-terminal-binder-refusal-2026-11-20.md`
- Independent canonical review: `prompt-exports/v25-r18g-e11-rss4-build-20261119-01/POSTTERMINAL-CANONICAL-COMPLETION-REVIEW-01.md` (SHA `e5eb932716a42983b8fc999054056bf6d1e8947eb463466622390eabffa6ddff`)
- Independent adjudication checklist: `prompt-exports/v25-r18g-e11-rss4-build-20261119-01/POSTTERMINAL-INDEPENDENT-ADJUDICATION-CHECKLIST-01.md` (SHA `a65c4ed07b009c1d9b655467099c53ed02ce817d4d14a3c0d8463f65aff932ae`)
- Implementer draft reserve: `FULL1-ROOT-RESERVE-FORWARD-ADOPTION-DRAFT-01.json` (SHA `74cdb7083188d5604c0b2ce186f1ff2b2b6bde24e0aa5655080d4a5ec8a68b04`)
- Implementer draft accounting: `FULL1-DETACHED-OUTPUT-ACCOUNTING-DRAFT-01.json` (SHA `32f4a347702f715534ddd35ca50c98154c47f5d113da0bc3ac027a32ff9a4ee1`)
