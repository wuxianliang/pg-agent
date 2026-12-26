**Oracle reconciliation**：2026-11-20，本次2路中1路完成（Oracle2/gpt-6.1-sol-fast-xhigh），Oracle/claude-opus-5-5未返回响应。第一次尝试因ignored文件selection索引失败，2路均未执行；清理selection后重新发送完整附件，不能把失败lane当通过。

B=`prompt-exports/v25-r18g-e11-rss4-build-20261119-01`。只审V3 request profile及V9 resource auditor，旧工具/RUN/source保持。以下逐项列出全部实质意见：

| 来源/意见 | checked evidence | disposition |
|---|---|---|
| Oracle2：V3精确请求目录/32小写hex采用canonical无LF、保留capture比较，resource/association函数原义不变 | V3 L8–30；固定outer register_spawn L583–595确写canonical(row)无LF；check_resources/check_association与旧profile尾部原字节相同。另独立review明确Path.parts允许等价`.`/分隔符归一化，当前内部callers产生规范rel，不能夸大为通用literal regex拒绝 | accepted |
| Oracle2：V9祖先表保留原字段和祖先顺序、拒绝同路径不同anchor | packed_readset在建表时typed_equal，恢复完整capture vector后再typed_equal；无省略stat/xattrs/absent/privacy字段 | accepted |
| Oracle2 P1：资格script_before/after相等但未join argv[3] | V9 load_request_profile L38附近确缺路径join；新V10显式e.script_before.path==e.argv[3]；新增correct_argv_wrong_script_pin负例 | accepted |
| Oracle2 P1：诊断tool未join原dispatch auditor pin | V9仅check原dispatch tool，未比较diag.tool；新V10 check(diag.tool)后typed_equal原auditor，新增correct_diagnostic_argv_wrong_tool_pin负例 | accepted |
| Oracle2限制：静态附件审查；virtual authority与两个合成capture不能证明4632真实readset尺寸/下游兼容；未附binder所以不能独立证明12MB | 对应报告与controls均明确virtual、未main、未RUN；8MB/12MB在磁盘binder V7 put_output原代码可核且未修改，真实尺寸须后续执行测量；readset新格式须独立解码复核 | accepted |
| Oracle lane失败，没有代码意见 | 工具返回The Context Builder query completed without a response；无可采纳review | unresolved |

V9 SHA87e7ffac5f24c2709f054103eda61b46063daeb531e5633588297bd026505abf保留；新V10 SHAeb1220053f2ca6a08d5a9172a2ed5f48ca4c6396dbddf606afd4ebb8da460d35，仅两处采用证据pin关联补齐。V3profile SHA db083317834d3feb143d38c62c70794616f3895e3f45441b647564df0c8352f8不变。实际资格控制及独立窄审仍应核验新版本，本文不是root采用或PREFIX/B1接受。

Oracle2全文保存在工具导出 `/Users/wxl/Projects/pg-agent/prompt-exports/oracle-review-2026-11-20-131203-new-chat-17c533-b74b.md`（工具实际返回路径，位于main checkout私有ignored目录；无改写/移动）。本报告记录本工作树的逐项核验，不将导出路径误当本工作树RUN。
