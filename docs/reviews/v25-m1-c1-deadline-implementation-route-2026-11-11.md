# v25 M1 C1 deadline 实施路线（2026-11-11）

本记录选择待实施路线，不是能力验收、冻结合同修订或 live 执行授权。C1 仍 UNVERIFIED，B3 NOT_GRANTED，M1 INCOMPLETE。§3.8 的原绝对 D、J=5s、未终止不放资格和 join_timeout 整进程非零退出全部保持。

## 选择与边界

采用既有私有 `v25-m1-c1-deadline-options-20261110-01/reports/DEADLINE_OPTIONS.md` 的候选一及 D1：自有绝对期限 TCP Connector → 固定 ureq 内置 RustlsConnector → 外层期限 guard；自有、完整登记的系统 resolver helper。不增加 DefaultConnector、默认 resolver、proxy/redirect fallback、依赖或 feature，不采用未经批准的地址 pin。每次调用独立 Agent，保持既有证书根、原 hostname/SNI 和证书验证，不跨调用复用旧 D/socket。

这一路线的公开 API 已有源码依据，尚未编译，不能由此认定总期限已经落实。固定依赖仍为 ureq3.3.0/rustls0.23.40；编译/配置检查发现公开 API 无法接线时，C1 停于具名阻塞，不修改缓存或在线补包。

## 必须落实的行为

- D 由 execute admission 创建并随 ticket/epoch 传入，包含排队；resolver、逐地址 connect、TLS、HTTP write/read、body 缓冲和解释前后的检查都使用同一 D，不在工作线程重新计时。剩余预算非正即拒绝新 IO，禁止 timeout floor、not_zero 或重置完整 timeout。
- 每个底层 partial/Interrupted/WouldBlock 循环及两层 maybe_await_input 缓存分支都检查 D。TLS 吞下底层错误也不能清除共享 expiry/error latch；外层 postcheck 将迟到或不确定结果保留为原 facts/SendUncertain，不能改为成功或声称未发送。原 HTTP status、部分 bytes、元数据和 wall_ms 在解释前保留。
- resolver helper 必须先登记真实 JoinHandle/身份，再调用系统解析。等待超时只停止本请求后续 connect/TLS/HTTP；不能丢弃 helper 或 receiver 就宣称已终止。主任务与所有 helper 的真实终止、join 完成分开记录。系统 DNS 不可取消是实际限制，不能宣传为 D 时已经停止。
- completion 不等于 join。D 时无 completion 或仍有任务/helper，owner 进入 Stopping、停止 admission；J 只用于终止与 join，不能继续发送。D+J 仍不能确认全部终止/join 时，独立存活的 owner/watchdog 必须执行 join_timeout 非零整进程退出。不能让它被阻塞 join 占住，也不能提前写 finished/settle、归还 permit 或主动解锁。
- 用户态时钟检查不能召回内核已接受的 bytes，也不能证明 CPU/系统调用可在 D 精确抢占。本实现不得据此放宽应用层 D 后发送；原 facts 保留不确定性，无法证明所需边界则如实阻断。它不新增第七 delta。

## 执行与证据

正式实现依赖 B3 稳定 API。当前 C1 pair 只做独立纯逻辑私有源稿，本记录不扩大其执行权限。后续 C1 pair 实现上述 transport 与明确 owner ports；C2/C4 完成真实 owner 生命周期接线。

live-http 只编译/配置检查，绝不发送 HTTP、解析真实 provider 域名或调用真实 provider。必须检查显式 connector/resolver 链、TLS 身份、无默认 fallback、独立 Agent 和 D 的流向。gate-fake 用同一 guard/状态机下的 Fake transport/resolver/时钟覆盖零预算、多地址耗尽、partial IO、Interrupted/WouldBlock、TLS 错误 latch、两层缓存、body/decode 迟到、shutdown 失败及 helper/clone 残留；实际本地 Fake 子进程覆盖 delayed/no completion、EOF、旧 ticket/epoch、join-timeout，证明不假 finish/settle、不提前放 permit/flock。不得用 Fake 通过声称真实网络时限已实测。

源码依据与现有 API 调查无需重做为新的普遍性 review。完整 C1 新 scope 实现仍按原计划一次审查、逐项对账、当前候选真实差分和独立验收；未知项不填 PASS。
