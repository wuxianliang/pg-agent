# v25 M1 C2 六 delta 引用哈希域核对（2026-11-11）

六项冻结 `python_trace_ref.sha256` 均与原生成代码定义的文档哈希精确一致；C2 准备时报告的 provenance mismatch 是哈希对象误读，不是真实合同冲突。六规则、v5、normalizer 和历史结果均不修改。本核对不是新的 delta 裁决，不授 C2 或 M1 PASS。

原 `v25/harness/deltas.py:398–403` 构造以下对象，并对其完整 canonical bytes 求 SHA256：

```python
{
    'format': 'v25-observed-python',
    'v': 1,
    'delta_id': delta_id,
    'trace': trace,
}
```

原 `v25/vectors/generate.py:439–442` 在最终向量文档中另加 `origin='observed'` 与 `status='accepted'`。引用哈希因此既不是 `/trace` 子值哈希，也不是最终文件的 bytes 哈希。必须严格按上述原 builder 的四字段及原 harness canonical（ensure_ascii=False、sort_keys=True、compact、allow_nan=False、UTF-8）解释，不能泛化为任意删字段、重写规则或全局忽略差异。最终向量文件完整 bytes 身份仍独立受 source manifest 保护。

协调者独立实跑：`prompt-exports/v25-m1-archive-resume-coordinator-20261111-01/c2-delta-reference-domain-independent-01/audit.py`，exit0、stderr0、自有进程组消失。六项 D-LEASE、D-RECOVER、D-TOKEN、D-NOIO、D-ERROR、D-TOOLLEASE 按原 builder 对象计算均精确等于冻结引用；仅 hash `/trace` 或最终文件则不等；实际变异 trace 的负控均不等。审计绑定原 builder、生成器、canonical 源及全部六文件、规则文件的 SHA/metadata，before=after。未执行原 oracle、PG、Rust 或产品业务。

原 C2 私有 `mapping03`、trace 诊断及错误域比较的 FAIL 原样保留，不能补写为 PASS。协调者核对结果单独保存，不覆盖准备包或历史 manifest。本结论只澄清原引用的编码对象；C2 仍等待正式 B3/C1 依赖，并须完成所有 durable/token/recovery/owner/六规则真实实现及验收。
