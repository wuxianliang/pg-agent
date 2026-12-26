# Prefix schema 五项失败：只读事实包（2026-11-14）

供 root 的单次定向 Oracle 裁决使用。仅诊断/建议；没有实施 reader、budget、producer、源码或原始证据改动，没有执行 evaluator、PG/provider 或审计重跑。source750 aggregate 仍为 `755b8a9456b1bdca20553d296d77752695ff321ddbe5aa6e85806b81a37fa5dd`。本报告不授予 prefix/FULL 接受或生产机会。

路径约定：`N=prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r5-static-v3`；`L=N/lanes/prefix`；`R=L/run-01`；`A=L/audit-02`。全部相对路径基于当前 worktree根 `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`。实际审计命令为 `…/dp2-v6/revisions/r8-audit-canonical-input/prefix-ACTUAL-AUDIT-COMMAND.json`，35307B/SHA `ca143bfa1aaf42e99e4a71eb46aae6ebac037c0199d386e0cdb6f6b796ad71e4`；实际 dispatch 792B/SHA `094728d75c5a8b77be266e6a41afb59a94624b72c5c99a33e651f63202c51632` 不变。r8变更仅工具；不是producer retry。

## 实际失败与原证 pins

`A/SUPPLEMENTAL-AUDIT.json.status=PASS_COMPLETED_P_SUPPLEMENTAL_ONLY`、`production_acceptance=false`。`A/SCHEMA-AUDIT.json` 有5组失败，内部 schema `exit=2/REJECTED`；其后 binder 以 `actual_schema_failure` 拒绝，对外 actual1。两种exit不是同一层。原 worker/outer的诊断exit2、278/23、clean、RETURNED_UNUSED和产品false字段不被本报告更改。

| 原证/工具 | Bytes | SHA256 |
|---|---:|---|

| A/SCHEMA-AUDIT.json | 3692 | `8815236241336696d6ae5241f21105f500bfaa33e3d851a43ae92cd185c875c5` |

| A/SCHEMA-BUNDLE.json | 1488722 | `75e9d840ce97bd6677b0f9b7e72d508de2a71d129b06876ba39bc3da4abb0256` |

| A/SUPPLEMENTAL-AUDIT.json | 1290 | `c393b710e61ec8eb2fffc3e0fa0d1fa3d0fcb26273257d59fc1febdf804717ef` |

| prefix reader | 72325 | `2d67219215b807ef13fb93d406ef8d6629fa00f15e83f2d2a159043d7e2a857e` |

| FULL reader | 78447 | `fff402ae90908743b67d4d2714fb6f1afa085918bf11c0eaef52fa6b9db903e5` |

| 原owner writer | 15701 | `cb726d70725b6eb7ed585530e4623519cb46636da6d38645ce8a22b286025fdf` |

| phase facts writer | 59800 | `2ffa437d4f0fd6a39017538aa19231bc01b8cae43aeb11fefb0d9b6a2cea4813` |

| A3 original writer | 32459 | `15582f4b78c9c32032797d4c3172733f2006dc833312d117776bf083e40a5b26` |

五组精确原因：`owner-terminal → json_canonical:owner/command-result.json`；`guardian-join → json_canonical:owner/registered-process-terminal.json`；`completion → json_canonical:owner/completion.json`；`compile-prefix → compile_prefix_evidence_count`；`supplemental → read_budget:guardian/batch/journal-case-set.json`。没有以生产失败替代这些工具冲突。

## 1–3：原owner pretty serializer与私有canonical检查不一致

原 `L/ROOT-OWNED-VALIDATION.py:17–21`，由现有已固定owner源码执行：

```python
def put(name,value,raw=False):
 b=value if raw else (json.dumps(value,sort_keys=True,ensure_ascii=True,indent=2)+'\n').encode()
 p=OWNER/name;fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
```

具名写点：`:138 command-result.json`、`:146 nested-terminal-independent-recheck.json`、`:151 registered-process-terminal.json`、`:172 prefix completion.json`（FULL同名`:176`）；`command-spawn.json`写点`:102`；`:93 root-release-snapshot.json`、`:94 command-intent.json`同用该put。下表7个实际原始文件均逐字节等于此serializer输出，不等于 `common.canonical(value)+LF`。

| R下原始路径 | Bytes | SHA256 |
|---|---:|---|

| owner/command-intent.json | 78236 | `72700ac8950bc3c6f30cb6b229ab2acd2c04541a2c9b4815968fd5e8a90bde06` |

| owner/command-result.json | 77119 | `a08ef6b2ecb390147f45228a1c5e67f5c0c5b126f44139c591d4cfa387c7910a` |

| owner/command-spawn.json | 76434 | `6c0d7f552210b26dd0f3b729589dfddbb8e1d30c2853b35b64aff7c954eeff54` |

| owner/completion.json | 249860 | `d9660f4c9c3259478a19b1bcf768958534dbf00e067eddf463b5f9f426e76b29` |

| owner/nested-terminal-independent-recheck.json | 174784 | `71251b6c68b8b93727e5617cb4fb8f1ef95222bd895fc73342ec92de638deb8c` |

| owner/registered-process-terminal.json | 73224 | `3fec1f028c50add9d712cd217ede08f0dfabbd6931de35d525d9c87432b9555a` |

| owner/root-release-snapshot.json | 2713 | `4b0ffde2c3185c812feaf3f184cab6b0e46eecb7f36a9f434cf803870882db7b` |

同类范围检查仅限实际SCHEMA-BUNDLE捕获的≤64MiB JSON元数据（排除非synthetic不解析的expected payload）加原owner/*.json，共332文件；仅上述7个不符合canonical。reader当前实际读取其中5个：command-result、registered-process-terminal、completion、command-spawn、nested-terminal-independent-recheck。后三个组的首处失败掩盖了同分支的spawn/nested后续检查；不能只修表面3文件。command-intent/root-release-snapshot目前不由Subject.json消费，不应为修复而新造要求。

私有prefix `Subject.json:222–234` / FULL`:224–236` 对所有JSON统一执行：

```python
raw = self._read(rel, capture, max_bytes=MAX_JSON_BYTES)
value = strict_json(raw)
require(canonical(value) + b'\n' == raw, 'json_canonical:' + rel)
```

最小待裁决面：仅对5个被消费的具名owner路径，在确认固定原owner writer身份后，要求**原pretty serializer精确bytes**；其余JSON继续原canonical规则。仍保留strict_json、原capture path/stat/xattr/hash、fd前后身份、清理/命令/来源/false语义全部检查。不得改原文件、生成canonical副本冒充原证，或允许任意JSON encoding。FULL和prefix有相同错误，修正若获授权应同时限定映射。

## 4：compile count23与evidence345是两个原生量

原 `v25/harness/m1_b1_phase_facts.py:506–536`：

```python
# :522–528
rows = list(builder.commands)
require(tuple(row['label'] for row in rows) == _COMPILE_LABELS, 'b1_phase_compile_prefix_order')
paths = _command_files(builder, rows)
for path in sorted(paths):
 record = capture_file(path, private=True)
 references.append(dict(path=record['path'], size=record['stat']['st_size'], sha256=record['sha256']))
# :531–533
document = dict(count=len(rows), order_sha256=_command_order_digest(rows), evidence=references)
builder.store.write('b1-phase-facts/compile-prefix.json', document)
```

`_command_files:428–499`返回的是**路径set**，不只command-result行。每个23compile命令，按原源码逐条派生15路径：

| 分类 | 每命令 | 23条总数 |
|---|---:|---:|
| commands/<label>.json、-intent.json、-resources.json、-terminal-check.json、.stdout、.stderr | 6 | 138 |
| guardian request.json、request.partial、inner-expectation.json、ACK.json | 4 | 92 |
| batch nested-owner result、intent、source.py、partial.stdout、partial.stderr | 5 | 115 |
| 合计 | 15 | 345 |

按每条实际row的terminal_binding.token及原inner-expectation.prefix派生的set恰好345；与实际document.evidence排序路径逐一完全相等，无缺失/额外，345路径唯一（request及.partial可同inode，但原set按路径计数）。这不是选择actual count作新阈值。

原 `compile-prefix.json`：120169B / SHA `39fb9736938dc03bdcf3adf97b36f615e1be39b201062ee12fb11aadcb26b04a`；字段仍恰为count/order_sha256/evidence；count23，evidence345。原 suite`:372–375`也明确只以count23和前23原command digest核compile。

私有prefix`:506–519` / FULL`:495–509`错误要求 `len(evidence)==23`，再将这23项与23个commands/<label>.json zip；原evidence第一组实际为排序ACK，修长度常量仍会错误。

最小待裁决面：保持count23/order_sha256/原23命令身份；按原15路径规则派生exact sorted set，逐项核原path/size/SHA及对应捕获，而非硬编码345或过滤actual。现bundle已捕获其中23个final command文件；若采用完整capture接口，另有**322个原证capture**须加入binder的schema_input_names/SCHEMA-BUNDLE。原345证据不能被删减或重写；root独立auditor已在核这些原始义务，本报告没有调用原validator重验业务。

## 5：journal是固定78,354,039B payload，私有64MiB JSON cap误套

原source750清单具名row：`v25/tests/fixtures/m1_a3_cases.json`，**78354039B / SHA `e972fcef306ab6afcf12ef8c97abaf8a4f64bb164fe21cf37bc71b3dc926ac6c`**。实际 `R/guardian/batch/journal-case-set.json`、source fixture以及canonical(value)+LF流式再编码的size/SHA三者完全相同。

冻结有限形状：format=`v25-a3-journal-cases`，v1；keys=`cases,format,lock_cases,m1_complete,oracle,required_ids,v`；762 cases、762 unique required_ids，case.id顺序与required_ids exact；3 lock cases；m1_complete=false。原 `_b1_document:273–281`要求这些关联/唯一性、原lock set及JSON类型；`_b1_requests3:284–297`逐个将case与requests的batch/journals/index路径、appends/faults/query域关联。没有调用freeze/prepare/python oracle或比较器生成这些事实。

原writer链：

```python
# v25/harness/m1_a3_contracts.py:267–272
document=json.loads((ROOT/FIXTURE).read_bytes());specs=document['cases']
require(document['lock_cases']==LOCK_CASES,'a3_lock_case_set')
require([s['id'] for s in specs]==document['required_ids'] and len({s['id'] for s in specs})==len(specs),'a3_frozen_ids')
require(sha256((ROOT/FIXTURE).read_bytes())==profile['journal_cases_sha256'],'a3_frozen_fixture_identity')
# :286
store.write('journal-case-set.json',document)
# common.py:86–89,219
# canonical = ensure_ascii=False, sort_keys=True, separators=(',',':'), allow_nan=False
encoded = value if raw else canonical(value) + b'\n'
```

`m1_b1_regression.py:314–329`另将document/request3实际文件capture与live canonical digest相等绑定；`phase_facts.py:567–573`将实际document与冻结fixture typed_equal并核requests/cases762。私有 `_supp_manifest`先核document-pin和manifest.payloads的原capture association，随后prefix`:971–978`/FULL`:1026ff`再对cases/required_ids关联检查。

私有两个reader`:43–45`的 `MAX_JSON_BYTES=64*1024*1024=67108864`、`MAX_PAYLOAD_BYTES=512*1024*1024=536870912`。`Subject.json`把journal套入64MiB；`_read:198–220`读取1MiB块并累积chunks，超过cap即read_budget，然后本应join/strict_json/重编码canonical/cache。实际超cap **11245175B**；落在既有512MiB payload预算内，但该常量目前只供jsonl等接口，不自动授权journal.json提额。64MiB是私有离线parser字节上限；不是原production journal上限、业务cases上限或13/8/6GiB磁盘准入。现有parser还会同时持有raw/字符串/解码对象/重新编码/缓存，文件字节上限并非RSS上限。

待root/Oracle选择，均仅限具名journal payload，不实施：

| 候选 | 保留与效果 | 代价/必须界定 |
|---|---|---|
| 按冻结source row的78354039B精确界限＋同一SHA，具名JSON入口 | 当前prefix与未来同source FULL均有相同静态上界；其他JSON继续64MiB；保留原strict_json/canonical及762关联 | 改变私有parser容量域；完整解码仍有放大，不能把78354039当RSS界限 |
| 仅journal改用既有512MiB payload预算 | 代码最少且具名，业务谓词不变 | 容量授权明显宽于已冻结需要；不能由当前78MB反推任何通用128/512MiB合法性 |
| 原capture/fd/hash逐块校验＋冻结size/SHA，再有限流式提取cases.id/required_ids等必要结构 | 不存整文件副本/完整对象；可保持低块内存，原全部payload字节身份仍核验 | 新增专用流式解析或冻结hash＋投影的等价证明；须保留strict类型/顺序/duplicate/canonical语义，不能以“只读到了IDs”代替全部原字节证明；实现面比精确具名cap大 |

## 容量/剩余修正面（尚未授权实施）

现journal文件已由原run物化，是原业务scratch/baseline6GiB域内的payload，不是新增audit输出；不能为“能读它”再收费78MB或整个baseline/whole-run增长。N/RESERVE-INVENTORY-v7.json的19未来对象是12个原capped metadata（7个markers+document/expected/request2/request3 pin+manifest）和7个postrun audit/index/delivery输出；journal本体不在这19项。原payload168787968B是A2 expected spill经验charge，也不能拿来声称已经证明审计RAM上界。

单纯具名parser读取不增加业务磁盘payload；完整compile capture映射若使SCHEMA-BUNDLE增加322个capture，则会增加**该postrun输出**的序列化stat/xattr/ancestor元数据，并影响相应index/delivery capture引用。旧SCHEMA-BUNDLE经验logical charge：prefix1546372B，FULL1875619B；当前A/SCHEMA-BUNDLE实际1488722B。不能无实测/模型就宣称新增322已被原R覆盖，也不能将旧R总额作floor或双计已物化文件。应在root授权具体映射后只重计受影响输出增量，保留max(B_accounting,A,D)及xattr经验条款，不重开whole-run reserve方法或生产资格。

预期最小私有面：两reader的具名owner编码/compile集合/journal读取入口；若采用完整capture接口，binder只增加缺失原capture集合；必要forward pins、fresh下一audit输出目录和审计命令body重绑。所有原owner/raw/evidence/fixture、source750及原serializer/比较器/producer不改；schema或产品false字段不转true。**尤其journal容量选择与新增capture输出增量先交root裁决，本报告没有实施。**
