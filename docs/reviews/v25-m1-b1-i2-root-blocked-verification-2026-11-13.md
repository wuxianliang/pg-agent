# B1 I2 root verification — BLOCKED

2026-11-13。I2/DP2 BLOCKED，I3 LOCKED；B1 UNVERIFIED / M1 INCOMPLETE。本文件是独立进度回执，不改已保护计划与I1对账。

I2实施session `7F561AF2-EF65-4E8B-B5BA-771FE3F128F4` 完成阻断交付：`docs/reviews/v25-m1-b1-i2-blocked-receipt-2026-11-13.md`，私有 `I2-BLOCKED-DELIVERY.json` SHA `e6943b806230946b2630ac4693db53b1d6a2a6f10bc14ed667ec6e909685c4b3`。协调者实际核delivery SHA、原external声明4670303 B/SHA `9780e2de3a603abaac108cfeb475c1ece7746fb5900ecf0d5b63ced5310f4dab` 未变、全部750当前source rows的size/SHA、I2 index全部583文件的bytes/SHA/mode。源aggregate为 `b8ecb28418e3fc19db4527e1a050c1c1eaf936c48d8b39bde119c1fe075a8295`。

协调者核actual terminal：inputs-01 exit1；W2 current/W3 diagnostic/W3 full-entry及named-function R4均exit0；首bounded verifier exit1/raw index bytes不符，保留原记录；第二verifier exit0只验证BLOCKED交付。R4保留原check ID/check_count1/whole functions/inverse/duplicate-normalized negatives，并明确external_qualified=false/source_finalization_accepted=false。不存在DP2 pass或运行资格。

独立只读session `C629C228-C040-4A39-95D9-D86526110B15` 已completed，确认同root/branch/HEAD和原声明SHA，独立完整stream1443成员447393968 B，所有差异仅device `16777233→16777230`，无read instability/其他已测字段差异；2898 package metadata同样仅device差异，1166原readset文件279322034 B已stream；32 archive/manifest/receipt/restore pins、262 extra files、8 exact member sets/restore mappings均匹配。未读1095 package非readset文件SHA仍为声明值，不作实测声明。该session实际只读重跑原validator，仍exit1/`b1_binding_current_metadata`；没有作因果归因或归一化。

独立报告的承重位置由协调者复核：`v25/harness/m1_b1_identity.py`原current_metadata谓词与I2记录一致；closeout§6.1 item3要求重验固定external1443，DP2 frozen/谓词冲突须停。不能将其他字段一致改判成metadata身份通过。保留旧声明、旧失败和全部原验收谓词。

runtime packages未构造，reserve metadata/input完整上界仍UNKNOWN，F_launch/preflight/freeze/upstream/root release未发生；prefix/FULL1/FULL2/PG/provider/Q/Git写均未实施。

恢复方案目前仅准备审阅草案：新命名external declaration、精确SHA与封闭差异报告，标记NOT_APPROVED/不被runtime引用。草案不激活合同、不修改旧protected文档或validator、不授DP2资格。只有用户明确批准新的固定声明身份后，才可实际重验并继续剩余I2与原顺序运行链。后续草案交付另记，不更改本次失败事实。
