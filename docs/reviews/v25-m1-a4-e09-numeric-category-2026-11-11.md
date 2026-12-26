# v25 M1 A4 E09 数值语义 category 投影检查点

实际状态：**A4 UNVERIFIED，M1 INCOMPLETE**。这是动态执行记录，不是冻结规范或放行 receipt；不改写历史失败。

E08 候选为691源/18owned，aggregate `5ffc48e16123a19e58d7c5830483350feb4e1647b1f2f23cdf92bc8a502b62e5`。单次 `prompt-exports/v25-m1-a4-pg-only-e08-diagnostic-20261110-01` / `-launcher` 实际entry/outer/launcher均exit1，driver -15，原因 `a4_numeric_python_category`。562 raw frames、561完成callbacks、382 result frames，其中98个PGNUM result（含最后未通过项）；完整229责任/27detector/24672 PGNUM未完成，不拼接其他候选成绩。

最后原帧为 `A4-PGNUM:SEED-0-0000-descriptor`。实际python_view.category为`dict`，冻结corpus为`int`；二者canonical完整476bytes均SHA `c5dee725e31019845054bb3a6a22ae5b786139fb2e6819fa0cab70cf8434055d`。原 `v25/vectors/generate_m1.py::semantic_view` 对含tool的descriptor明确取 `tool.parameters.properties.x.default` 的Python类型，canonical仍编码完整根对象；测试driver却直接以根 `v.category()` 填写metadata。这是测试driver投影缺陷，不是修改corpus或放宽比较器的理由。

协调者无PG/无Rust/不改ROOT的 `e09-numeric-category-repro-01` 使用本次原始失败帧、冻结原case及原semantic_view/compare_numeric：重现原category拒绝；仅在内存纠正metadata后原完整比较通过，四种错误category仍被拒。该控制不是Rust修复通过，也不是回填未序列化的历史expected。

另以原hash冻结corpus完整遍历24672行核category域，见 `e09-frozen-category-domain-audit-01`：24637 Python accepted、10 rejected、25 not_returned；旧根投影将错12288个descriptor（5798 default int、6490 default float）。其余实际根类别为int/float/dict/str/list。三个seed各8192行，另96固定行；corpus前后size/SHA不变。这是投影范围核证，不代替真实Rust/PG重放，不仅对最后失败项做特殊化。

协调者独立 `e08-diagnostic-failure-independent-audit-01` 核对source/Python/tools/prepared home/cache、125包7997源及full-e07旧五产物/driver稳定；旧build db4ffb与新harness5ffc分别绑定，没有新编译。56份去重原日志size/SHA、562帧及561callback逐hash、28具体进程组gone已核。六个bad-Z实际held-COMMIT观测均stage=commit/pending=true，正确side为idle/xact_start=None，支持E08分类修复，但不代替完整A4。

失败runtime实际CLOSED/FAILED_RUNTIME_RETAINED、postmaster.pid缺席、ps无PG；978file/29dir稳定副本和原现场逐bytes/身份核同。原PGlog1566819bytes，SHA `88b5a64a044b98430f4cfafacd459e09a02b8c039df267bacb5d822d2533fa64`。原现场及copy保留，不删除、不chmod。pair已Completed/RETURNED。最终精确manifest SHA `26c511cd631a7993cb7ec789561a85925b6cc962d0126a28b23c727b3ad614dc` 的2241记录（2158file/83dir）全部scope字节/权限/身份已独立核；最终28精确receipts/60原日志及28具体groups gone也全核。56日志初审与60最终集合重叠，不相加；私有closeout导入/日志定位错误和seal脚本失败原样保留，与诊断失败分开。证据为 `e08-diagnostic-artifact-independent-audit-01`、`e08-diagnostic-final-logs-and-groups-independent-audit-01`。

独立证据统一位于 `prompt-exports/v25-m1-e05-resume-coordinator-20261110-02/`。E08终态及最终manifest核合后，同pair已仅获E09源码修复授权：新私有 `v25-m1-a4-numeric-category-repair-20261111-01`，唯一ROOT所有权为测试driver；只修category投影及同文件最小local Rust控制，另690/Python不变。本run不Cargo/PG/newhome/target/旧binary/full；先原bytes归档、新候选/freeze、无PG/static控制和未执行fresh full提案，HANDOFF/精确manifest后Completed。实际Rust控制必须随后fresh编译执行，不能把Python探针当Rust通过。新候选现已冻结为 `2dd3a8163af644c20e213844e592c496ffe947d36ea858b76b145068d259038f`／691源/18owned。协调者独立核全部旧新691原bytes/map/18owned及aggregate，精确仅driver1变化/690不变；除去新helper、单metadata替换、既有local中的一次控制调用及附录后，driver全文精确还原旧bytes。19个literal golden全部调用原semantic_view核category与完整canonical，fresh官方static实际exit0。修复manifest SHA `e9a20fe8f9864e33cc7c155f9572e6a61e934b6d8ebd8b57c779813f31c851a9` 的3428精确工件（2158file/1269dir/1原symlink负控）、32精确commands/80原logs/32groups及历史build-binding前后相等已独立核合。证据 `e09-repair-source-independent-audit-01`、`e09-repair-independent-static-execution-01`、`e09-repair-artifact-independent-audit-01`、`e09-repair-commands-independent-audit-01`。

full提案manifest SHA `189a56c0a4cf68e8f8ce688149e69fe1bc3c029be91226a7431019a2e0d31877` 三脚本仅受控身份/路径rebase，monitor函数AST/原完整case与39+4命令/floor/deadline不变，见 `e09-full-proposal-independent-audit-01`。其额外路径缺席检查的parents层级错误由 `e09-full-fresh-paths-supplement-01` 明确更正并核四个准确prompt-exports输出路径；无执行混入。实际最近free18584064000bytes，ps无PG。

修复pair已Completed/PG NOT_TAKEN，随后单独获首fresh full `v25-m1-a4-full-e09-20261111-01` / `-launcher` 一次执行及唯一PG所有权。启动前须重核13GiB和全部身份；完整新home/target/39前置/4后置/A2 224813/A3 762/三锁/229/27/24672/seeds及R01–R11不减。禁止ROOT修改、自动retry、第二batch或旧binary替代；当次结果待独立核验，独立第二批由协调者另排。Rust driver变化使旧binary失去新候选验证资格；最终同候选两fresh home/target完整批次、R01–R11及原全部Done when仍强制。全部历史P0–A4证据、失败、cache、target及runtime保留；不修改reference/cases/compare/PGNUM/codec/SQL或A1–A3，无Git暂存/提交/推送。
