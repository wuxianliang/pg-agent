# R18G prefix launch — durable continuation checkpoint

2026-11-19, Asia/Shanghai. **Fresh PREFIX_ONLY is running; B1 UNVERIFIED, M1 INCOMPLETE. FULL1 has not started.** Existing E11 2→4 GiB and closeout authorization remains applicable. No source change, historical attempt replay, incomplete commit/push, real provider/PG or external-cache deletion in this continuation.

## Current worktree and immutable source

ROOT `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`; branch `v25/m1-b1-closeout-2026-11-15`; HEAD `324ca7396b7f72ce5de8555766162bed618a630f`.
Source753 / aggregate `9b0680dd6f2270e04bac869a6b14114b3c98e097e01dbf856f725e7ed7c91b15`; regression frozen SHA `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`. Actual final renderer and PREPARE checked current source. Current worktree/Data/venv device16777229, baseline declaration device16777226 retained. Old device16777231 observations and execution scopes stay historical; UUID continuity is unproven.

B = ROOT/`prompt-exports/v25-r18g-e11-rss4-build-20261119-01`.
REV = ROOT/`prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions`.
QD = REV/`r18g-resume-device-refresh-01/qualification`.
TARGET = REV/`r18g-e11-rss4-prefix-release-01`.
L = TARGET/`lanes/prefix`; G = L/`run-01/guardian`; O = L/`run-01/owner`.

## Completed current-device adoption and package review

Independent reports (under docs/reviews):

- `v25-m1-b1-r18g-current-device-inputs-independent-review-2026-11-19.md`:6954B / SHA5413ea2e935e576552436e189e65f12a7490f836f8fb45c4c782bc29f920aeef.
- `v25-m1-b1-r18g-prefix-v5-device-policy-independent-review-2026-11-19.md`:9280B / SHA9edcc4a498560e4101695db5c6935f7545dc9b3df80a1e7db8a65eaf1807a730.
- `v25-m1-b1-r18g-final-prefix-package-independent-review-2026-11-19.md`:9204B / SHAe0e885334363052d4ed34a272a0c04517e5ca042f281c6df36d4ed8884ac9915.

All scoped PASS, not runtime/B1 acceptance. QG2 remains source authority; QD actual capture/check plus separate root receipt establishes current-device input authority. No old producer false flags were rewritten.

Root immutable receipts:

| File | Bytes | SHA256 |
| --- | ---: | --- |
| QD/ROOT-CURRENT-DEVICE-INPUTS-ACCEPTANCE-R18G.json |2278|1e1ff71e5cbead254e4925cc493fe74f7a5554d1d70a7a9db46377714d837a38|
| B/ROOT-PREFIX-DETACHED-OUTPUT-ACCOUNTING-V5-01.json |2874|9a55c36a1f03b4ec4d311e4ab7fff6a1290a4f15d3a46d071c9fe0c9e3592d69|
| B/ROOT-PREFIX-RESERVE-DISPOSITION-V5-01.json |3319|50836dc201d4bf372029b112aabb8c50d4d911d036e6eda28afdcd30d35bd665|
| B/PREFIX-FINAL-RENDER-EXECUTION-01.json |2649|d8cc149131c73cd81bde57765b2657b2b7103de99ec16344c85fe75252d73aef|
| B/PREFIX-FINAL-UNSIGNED-SNAPSHOT-01.json |45058|f3d01be937956e02012944441fbbc23bcf66b81a3add6aa913d3d9dc3be8ede2|
| B/ROOT-PREFIX-PACKAGE-APPROVAL-01.json |10743|b1724d4923ea333386389c9d1f5550b71ce96702e6639762a638ec810cbacaaa|

Reserve adopted as explicit APFS policy, not allocation theorem: delta548864, R183848960, required F14142492672. Full allowance remains charged at both F checks. Signer snapshot/dry-run/sign/verify completed; only candidate→lane→manifest→upstream envelopes changed,22 technical members preserved. Signed upstream SHA `dcd07280c5fd524ee2bc0c897e3f89da3705a53d9fdaace88fa58a5d915b5a5e`.

## One-shot PREPARE and detached launch actually executed

PREPARE exact14-key spec env, approved installed Python `-I -B`, repo root: exit0/empty stderr, 2026-11-19T01:53:37.926084Z→01:53:43.202535Z. Fresh PG/build-process absence check, original capture/check, cache and OS guard passed. Available F14814011392 at PREPARE. B/PREFIX-PREPARE-INTENT-01.json and PREFIX-PREPARE-EXECUTION-01.json preserve the attempt; execution SHA `cb6dd1bacd64fab461ed6aa3543427baffb152b00ef356c007214452b00363f6`.

- L/preflight-01/FROZEN.json:22257B / SHAd92c460df298dfda4f02b8d2192c12023ff38db558292bb4d8ee253209eb99d5.
- L/ROOT-RELEASE.json:3033B / SHA8e252ca1a062d8a5eb3bb2dbd209ac92c1a33c62248a7421c8890e8b85149697.
- LAUNCH-DETACHED.py invoked once with this actual release digest, immediately returned exit0. Launch2026-11-19T01:54:19Z /北京时间09:54:19; owner PID/expected PGID/SID32187; launcher32124; returned_without_wait=true.
- Later actual ps: owner32187 PPID1, process-group32187, session-leader state. Guardian32190 PPID32187. At~2min174 heartbeat files, ownedRSS~967MB, commands_started10, no abort/terminal result. This is a point observation, not continuing liveness proof.

Never re-run PREPARE or this consumed launcher/lane. Continue read-only monitoring G/heartbeats, G/abort-before-cleanup.json, G/outer-result.json, G/launcher-failure.json and O/{completion,launcher-failure,command-result}.json; L/launch.log is bounded owner-only output. Expected diagnostic exit2 reason b1_a2_memory_prefix_stop,278commands/23compileprefix, PG unused. A launcher-failure with that named diagnostic is expected only when the complete original reader/owner terminal predicates pass; other failure remains failure. Missing completion is not acceptance.

## Oracle reconciliation

One of two integration-review lanes completed; Claude `claude-opus-5-5` returned no response. Codex `gpt-6.1-sol-fast-xhigh` completed static review with no findings. First attempt was pre-provider selection admission failure, not a code failure; invalid ignored-file selection entries were removed before one bounded retry with exact attachments. No further retry.

Material claims from the completed lane, checked against final independent review and actual scripts:

| Claim/source | Checked evidence | Disposition |
| --- | --- | --- |
| Codex: device29/R183848960 prefix integration coherent | Final independent package review/current wrapper and reserve guards | accepted |
| Codex: candidate→lane→manifest→upstream preserves technical bytes/result false flags | Reviewed signer and actual signed-closure verify | accepted |
| Codex: PREPARE needs signed upstream SHA, launcher needs actual ROOT-RELEASE SHA | Actual PREPARE exit0 and launcher receipt above | accepted |
| Codex: new session/DEVNULL detaches owner | Actual launcher bytes, returned receipt and later PPID1 observation | accepted |
| Codex: static review performs no hash/runtime validation; diagnostic exit2 needs separate acceptance and is not B1 PASS | Reviewer scope and original owner completion predicates | accepted |
| Claude: no substantive response supplied | Oracle group failed lane | unresolved |

Full exported group (outside this worktree; do not silently substitute paths): `/Users/wxl/Projects/pg-agent/prompt-exports/oracle-review-2026-11-19-095121-new-chat-9ad9da-6ad2.md`.

## Next work and storage

Collect actual prefix terminal evidence, run original prefix reader and obtain independent/root prefix disposition before constructing FULL1. Implementer sessionCA903C7A-C813-41B0-90DE-760BACCF89E8 is assigned bounded FULL1 route/readiness work while root monitors; reviewer5C5B0B9D-7087-44F6-928C-EB7F0EFC5037 completed final package report and can review actual prefix evidence later. No final FULL lane or fake prefix receipt is authorized as a shortcut.

## In-flight successor and audit tooling update

While prefix runs, both authorized pairs continued. Implementer delivered B/FULL1-SUCCESSOR-HANDOFF-01.md and FULL1 private preview02, but root requested exact old-admission predicate mapping. B/FULL1-ADMISSION-EQUIVALENCE-DELTA-01.md found real opportunity mismatch and omitted forward-module/acceptance/capture-route/nofollow joins. **RendererV2/preview02/signerV3 are blocked and must not be released.** Implementer is correcting NEW versions/private previews, preserving all old bytes and missing actual prefix/FULL reserve/forward-acceptance gates. Read its eventual correction handoff before selecting versions. No final FULL target exists.

Reviewer delivered B/POSTTERMINAL-TOOLS-HANDOFF-01.md, POSTTERMINAL-DISPATCH-TEMPLATE-01.json and POSTTERMINAL-COMMANDS-01.sh. BinderV1 is22606B/SHA142df85faf6f1aac32c5e92d01ae6787564846b0428f1d96237853b4c676727d; resource auditV1 is17004B/SHA8231826a97f85bbd25cfee53e92c66a8dfd3ae7d76017a67cbd20eac9f5159e6. Root read both complete tools. Neither actual audit was dispatched yet; the template deliberately has authorization/immutability=false. Only after actual expected terminal and quiescence may root create a fresh external dispatch with exact pins, acceptance flags false. Resource output explicitly distinguishes sampled predicates from unavailable parent per-process rows/cleanup-continuity proof; original recipe semantics and historical addenda are being checked before actual adjudication. No missing data may be fabricated. Binder must retain complete schema.run and supplemental timing checks, not schema-only PASS.

Latest root point observation: elapsed2943s (~49min),228 commands started,3448 heartbeat files/latest age0.7s,ownedRSS1812627456B,free12850532352B,no terminal/abort files. Earlier actual133 then142 completed command records all matched expected exit with no cancel/timeout/monitor failure; these are point progress observations, not prefix acceptance. Root remains sole monitor.

Ten prior verified archives remain complete; do not repeat pack work or delete test source. Protected dependencies remain expanded. Historical FULL1 admission16436834304 exceeds current capacity and prefix itself consumes disk. No lowering guards. External Chrome model cache remains unapproved and untouched. Only after FULL1/FULL2 actual validator+independent acceptance and closure docs may explicit-path milestone commit/push occur; B1/M1 currently incomplete.
