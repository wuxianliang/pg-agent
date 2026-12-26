# v25 M1 B3 私有源码草稿检查点（2026-11-11）

B3 正式工作仍 NOT_GRANTED / UNCOMPILED_UNVERIFIED，M1 INCOMPLETE。实施 pair `1262C11C-73CF-4EBE-A6E0-E5C2D0D4ADF8` 已 Completed；本次只完成私有草稿，不代表 registry、六语言或 launcher 验收。正式实施等待 B1/B2 放行，不能以本检查点代替依赖。

私有根为 `prompt-exports/v25-m1-b3-source-draft-20261111-01`。可读候选为 `candidate-v2`，18项源码中16份 Rust，aggregate `d866b0758651c3309c9c01a10406c59f0507b8928b25622a564f36ba9e2d7036`。三 native driver 是 exit2 拒绝骨架，24项 native 测试及两项 compile-fail 仅为未运行源码。19项明确缺口保存在 `UNBOUND.json`，包含原构造器接缝、同次 A4 reader 来源、B2/FD/owner、六语言离线资源、真实 launcher/guard 见证与 importer。没有产品 build identity，B1/B2 接口仍 UNBOUND。

协调者独立执行 `prompt-exports/v25-m1-archive-resume-coordinator-20261111-01/b3-private-draft-independent-01/audit.py`，actual exit0、stderr0、自有组消失。实际核验：

- manifest SHA256 `4674f4b7b4418ecd66a389b7e554df6f33d87ad36e7573faad32ac3e78b66cfa`，221份 payload、17目录及manifest/checksum共223文件；逐路径当前 bytes、metadata、权限、xattrs 及审计前后相等。
- 18项候选源码的精确aggregate、16 Rust文件、29条实际managed命令、58份raw日志size/SHA，五份非零命令原样保留；29个已知进程组当前全部消失。
- 3606条v5与24794条v6新责任映射逐原行SHA/ID/source/pointer/owner核合，并实际读取全部原source pointers；v5 applicability指纹域保持，v6按原ensure_ascii编码，13描述性负控无casehash，1500处large expected从原pointer读取，77946份expected hash核合。
- 279项原Python兼容引用及11条未来命令保持未运行、无build、entrypoint未实现及资格未授予。
- 原B3prep归档/manifest/receipt与restore record SHA重新核对，30路径逐历史→restore→当前映射核合；restore device16777229与当前16777226差异被显式记录，restore/current inode及内容、权限、uid/gid、mtime、xattrs保持。原因UNKNOWN；不回填旧manifest/mapping、不宣称历史identity相等。

独立迁移结果另存上述审计根 `device-transition-map.json`；原草稿中的 `UNVERIFIED_PENDING_COORDINATOR_INDEPENDENT_AUDIT` 是当时状态，原文件不回写。本检查点只接受私有草稿完整性和静态证据，不能把格式/语法检查当类型、链接、Rust或语言业务运行。旧pointer路径错误、JSONL schema错误、格式失败及错误candidate均保留。

没有修改产品ROOT、v24、冻结合同、旧receipt/manifest或Git设置；没有暂存、提交、推送、启动PG、真实provider、安装或联网。后续正式B3仍须完成全部Done when、真实六语言完整生命周期、三个native实际launcher与真实attestation、全量PGNUM及批准来源/变更零spawn、FD/秘密/guard/有限清理，并由协调者独立验收。
