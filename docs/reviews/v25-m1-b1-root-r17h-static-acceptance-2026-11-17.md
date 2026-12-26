# B1 r17h root 静态接受（static candidate only）— 2026-11-17

**状态：`accepted: true`，仅接受 r17h 静态 substrate（static candidate）。`production_authorized=false`、`lane_acceptance=false`、`b1_acceptance=false`、`m1_complete=false`。FULL1/FULL2 execution 由本接受锁定；无 prefix retry；无 Git write；HEAD `324ca7396b7f72ce5de8555766162bed618a630f`（分支 `v25/m1-b1-closeout-2026-11-15`）不变。**

机器可读版本：`docs/reviews/v25-m1-b1-root-r17h-static-acceptance-2026-11-17.json`（32138 B / `7ce987b413b0e11d451e502f223973f0500176cdc06fde48cc77740fd55b0a5a`），format `c01.r17h.root-static-acceptance.v1`。`accepted_by: root-coordinator`。本文件是 A2：root coordinator 对**已经决定**的 r17h 静态接受做机械渲染，不重判 A1。

## 接受依据

A1 是独立基础，root 决定是另一个 act：本接受不改写、不重判 A1 的任何结论，也不把 A1 的 PASS 当作 lane、run、B1 或生产授权。

| 依据 | 大小 | SHA-256 | 结论 |
|---|---:|---|---|
| `docs/reviews/v25-m1-b1-r17h-source-refresh-independent-review-2026-11-17.md` | 19,618 | `e63169cb3b928bf60ed117998e5cbaf3fdabd7e87ee866d6adfe9df3ef4fed53` | `ACCEPTED`；`blocking: []`；09:09 时点的 static candidate |
| `docs/reviews/v25-m1-b1-r17h-source-refresh-independent-review-addendum-01-2026-11-17.md` | 12,444 | `48cc2505b2009a66b0d37e005d5ea617afbffc836ae7487c4d58c96552b57093` | `PASS`；`blocking: []`；`root_acceptance: false` |
| `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/SOURCE-REFRESH-R17H-INDEPENDENT-REVIEW-ADDENDUM-01.json` | 13,643 | `d7e7c4ef7d31e90a5aeeccd9f9469de0f87a6a8067e1abd0c636c50efe151532` | receipt：`verdict=PASS`、`blocking=[]`、`static_candidate_still_holds=true` |

A1 的实质结论（本接受据以成立，不复算）：09:09 审阅所认证的 source / qualification / R4 / control 字节与两条 FULL lane release set 未变；prefix release shell 实际是 **8/8** 文件改写（checklist 只列了 3 个），每一个变化字节都可由 01:12:41Z root signature 与 01:14:07Z reserve repair 解释，且 8 个文件全部被逐字节重建回 reviewed pin；`signed/prefix` 8/8 与 lane 文件逐字节相等，mirror 不新增任何引用。`blocking: []`。

需要区分时点：09:09 审阅描述的是当时的 static candidate；01:12 之后的 signature、01:14 的 reserve repair、01:53 的 PREPARE 与 02:17–03:29 的 prefix run 都是 A1 记录的 scope transition。本接受锁定的是**静态 substrate**，不是对 lane 当前字节状态的描述，也不接受那次 run。

## 固定 pin

下表 57 个 distinct 文件，`size` / `sha256` / `mode` 均在写出时从实际字节重算；路径相对 worktree root（JSON 存绝对路径）。`域` 列列出该文件在结构化域中的角色，重复角色已合并。

| 域 | 路径 | 大小 | SHA-256 | mode |
|---|---|---:|---|---|
| independent_review | `docs/reviews/v25-m1-b1-r17h-source-refresh-independent-review-2026-11-17.md` | 19,618 | `e63169cb3b928bf60ed117998e5cbaf3fdabd7e87ee866d6adfe9df3ef4fed53` | 0600 |
| independent_review | `docs/reviews/v25-m1-b1-r17h-source-refresh-independent-review-addendum-01-2026-11-17.md` | 12,444 | `48cc2505b2009a66b0d37e005d5ea617afbffc836ae7487c4d58c96552b57093` | 0600 |
| independent_review | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/SOURCE-REFRESH-R17H-INDEPENDENT-REVIEW-ADDENDUM-01.json` | 13,643 | `d7e7c4ef7d31e90a5aeeccd9f9469de0f87a6a8067e1abd0c636c50efe151532` | 0600 |
| source | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/qualification/CANDIDATE-SOURCE.json` | 95,888 | `8c963492162665247c0328e6999a6b4d1b245b10097e8c71153450d8932763e9` | 0600 |
| source | `v25/vectors/v6/canonical/pg_numeric.json` | 111,715,893 | `2eeb35b9eb76c96037b560f8265f3664f0a19823aba111afae63aacc25263ee3` | 0600 |
| qualification | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/qualification/FORMAL-B1INPUTS-CAPTURE-R17H.json` | 193,716 | `d103fdd709bf205355778b938ef17710fb83f5667a77be5813de62c30d5d69c9` | 0600 |
| qualification | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/qualification/FORMAL-EXTERNAL-IDENTITY-R17H.json` | 1,093,609 | `370584008cc28cb4e173ff0716d4f5879e0d744a0f85269642ff511fe37a3d74` | 0600 |
| qualification | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/qualification/PYTHON-CLOSURE-R17.json` | 21,916 | `6b6ffa824d29d405893db612c33dd883e87ea7986e3ff6f57756992005ab5a03` | 0600 |
| qualification | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/qualification/QUALIFICATION-RESULT-R17H.json` | 3,206 | `7bf167b6bddfd0c52dcef13edb90fd2f982232929137e06938c621e525219cc1` | 0600 |
| qualification | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/qualification/QUALIFICATION-REBIND-R17H.json` | 3,574 | `5e9f08e6dc048fdb6b95fd897e0e7e581d3cbd14c08485496a86fa4d8ac85e22` | 0600 |
| qualification | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17-wi3-rss4gib-01/qualification/EXTERNAL-R17-DECLARATION.json` | 4,670,303 | `19098b9b9530972483ff03bf5a2d19454c9416ca983b6147a6957a298209b347` | 0600 |
| qualification | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17d-release-01/qualification/FINAL-SOURCE-QUALIFICATION-HANDOFF-R17.json` | 7,181 | `73391da86a9a01048b608b1a9fb23f69fe49e212028c3302439e9e2862f04244` | 0600 |
| r4 | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/qualification/R4-INPUTS-R17H.json` | 3,080 | `168b9b4415fd63bb24fa6eb33c9e5db43db2a8dbfc211c3979dc2eb2cb562698` | 0600 |
| r4 | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/qualification/r4-rebind.py` | 6,359 | `c7e9368e162d63028062d070c511813ae5cf8f7f0f668402b820ed13b3ffd388` | 0600 |
| r4 | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/qualification/R4-REBIND-RECEIPT.json` | 1,746 | `14f948be391be5392dc06bef088703657e214d257fe0013e0e7474b826498bea` | 0600 |
| capacity | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/qualification/RESERVE-DELTA-CHECK.json` | 9,520 | `22cf535de320b70d44a1a4a0d630368c81ec31c610a8455c4834aeb6841ff25e` | 0600 |
| capacity, prefix_lane | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/prefix/RESERVE-ADMISSION.json` | 2,056 | `0d5a7fb124b9b668dc6f8ce72f1e9f12eefe1039dc153da1cbcc53a357f436b6` | 0600 |
| capacity, full_lanes | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full1/RESERVE-ADMISSION.json` | 4,281 | `5aa8a601650d8231491ef1fc2aafc8da73353e8d74cde06fcb163f937de8bc21` | 0600 |
| capacity, full_lanes | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full2/RESERVE-ADMISSION.json` | 4,281 | `90f4e9644fc6534b9782288049c81ab7f8bbb096d1f5d0b4d0785f9fd841254b` | 0600 |
| package, prefix_lane | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/prefix/PACKAGE-MANIFEST.json` | 6,854 | `21dc529ef6ba583612189a33602583c3862305bb464f779978fc197f970a1e18` | 0600 |
| package, full_lanes | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full1/PACKAGE-MANIFEST.json` | 6,833 | `299ba02f966d5745217fc75af73ce145094abf64eca93195b6b210623649c2e8` | 0600 |
| package, full_lanes | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full2/PACKAGE-MANIFEST.json` | 6,833 | `a1d7bfcdc94e25ef5ffc380dde2caa3c42801ac9c4bfaf0d796fa07761c59db6` | 0600 |
| package | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/MIRROR-R17H-SIGNED.json` | 6,279 | `c79b76342a79530f500ddef2b84a69cf51a77754d96ebb977f94ecbc3c4437a7` | 0600 |
| controls | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/SIGN-R17H-RESULT.json` | 3,706 | `d2e9cbc6ad8209ae355ccf7b9f077c011a178b111f42104ecffcf6f0b960e211` | 0600 |
| controls | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/REPAIR-R17H-RESERVE-STAGE.json` | 9,244 | `8b8ed80e0d210fc01bf86769e492ac97465bb0f11b0c477a1a83554b5d4cce92` | 0600 |
| controls | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/ROOT-PREFIX-R17H-RELEASE-ADMISSION-02.json` | 6,636 | `ae418e90029fd9fc00710135efb7dd1f10f5f08abb7d3a9522c940e8143ebe29` | 0600 |
| controls | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/VERIFY-SIGNED-R17H-RECEIPT.json` | 3,419 | `b824d820db9469bf3eb2e6d39d6894752232d3cf0136c481a8cf9271462d0162` | 0600 |
| controls | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/prefix/PREPARE.py` | 13,609 | `50ab405ec06989c1836a2599f440fdc78d36402086f9669df59cf3a3eaf2fce4` | 0600 |
| prefix_lane | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/prefix/LANE-RELEASE-FIELD-CONTRACT.json` | 2,134 | `b86d89cf1b243ec82b2ea920772fb5be443982e944c54481d0c319f6770f8935` | 0600 |
| prefix_lane | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/prefix/LITERAL-SPEC.json` | 125,910 | `a25be9766158f35b4184fa406eda0857c58eed9bfb2ed0832d7842f3df7189aa` | 0600 |
| prefix_lane | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/prefix/ROOT-CANDIDATE-RELEASE.json` | 1,992 | `bd2ba34f5af9cda1937ee2b4b01871fdc337ea7f145d5fdd230815ff086862a2` | 0600 |
| prefix_lane | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/prefix/ROOT-OWNED-VALIDATION.py` | 15,841 | `f59f558ae0dd1c48d3c2b13c492dc47f92da5bfc9d62871b2b502795c86879c4` | 0600 |
| prefix_lane | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/prefix/ROOT-OWNER-LAUNCH.json` | 1,202 | `df898d1a36acbe8c9170dbc3a7ee5e16450183a9532d96019b8547cb94e52a32` | 0600 |
| prefix_lane | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/prefix/UPSTREAM-INPUTS.json` | 3,572 | `2167ff4f06ad74409385d45619de2f2e1c14fb4f5cc37a583631e62aeaf51dc2` | 0600 |
| full_lanes | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full1/LANE-RELEASE-FIELD-CONTRACT.json` | 4,094 | `c84ca7406f0caab362750bfff9c2cfbbb070e339f20d2f58f1eb8fd511b28daa` | 0600 |
| full_lanes | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full1/LITERAL-SPEC.json` | 125,431 | `2fa20a53c315f570b104fb0d303fa42f3856fac961bafaed0fa80cfdede072c1` | 0600 |
| full_lanes | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full1/ROOT-CANDIDATE-RELEASE.json` | 1,995 | `8b93e6a635602296bc4454eefafba02684381abadd6e9587900aa1d281186d4b` | 0600 |
| full_lanes | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full1/ROOT-OWNED-VALIDATION.py` | 21,281 | `b2a5e9cffaefee8a3a1306c0d63cd2f49f9a26ef5c34b2c93d39d329923af1a9` | 0600 |
| full_lanes | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full1/ROOT-OWNER-LAUNCH.json` | 1,200 | `bfe6581c45389f35061fcdfd40e78bb0df121abb0f21dd03a4cee47b0dda2abd` | 0600 |
| full_lanes | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full1/UPSTREAM-INPUTS.json` | 3,573 | `ce02ea659d862a406312f297bfc2f81b0b811910dcac15a2e6e7bfed40d546cc` | 0600 |
| full_lanes | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full2/LANE-RELEASE-FIELD-CONTRACT.json` | 4,091 | `94d15fe6d9d4f0b311a7fc283f75ba455a4140304abba82d31d6b1d90b46b4f6` | 0600 |
| full_lanes | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full2/LITERAL-SPEC.json` | 125,431 | `7415320f4e2acb4df1f73672372d7061f03ff2f0398ea44e4d6712490aaf2cc5` | 0600 |
| full_lanes | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full2/ROOT-CANDIDATE-RELEASE.json` | 1,995 | `658f192a86651a328b3b7cd959376ccc5d9f465e1669d31c7b503e07f45bef28` | 0600 |
| full_lanes | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full2/ROOT-OWNED-VALIDATION.py` | 21,281 | `8fab3950a441bf29432456f3fb3ace716c4cdc945a45504f4db5c5885741d46b` | 0600 |
| full_lanes | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full2/ROOT-OWNER-LAUNCH.json` | 1,200 | `507c4e8743f44184d857321b3bb969538d1d0ef9eb7c1eaa5b2bb05ab3899f7f` | 0600 |
| full_lanes | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full2/UPSTREAM-INPUTS.json` | 3,573 | `91626e25a9e6d960af42e9e45eac69524b9c988c1965cbe300859f069ab563b0` | 0600 |
| mirror | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/signed/prefix/LANE-RELEASE-FIELD-CONTRACT.json` | 2,134 | `b86d89cf1b243ec82b2ea920772fb5be443982e944c54481d0c319f6770f8935` | 0600 |
| mirror | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/signed/prefix/LITERAL-SPEC.json` | 125,910 | `a25be9766158f35b4184fa406eda0857c58eed9bfb2ed0832d7842f3df7189aa` | 0600 |
| mirror | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/signed/prefix/PACKAGE-MANIFEST.json` | 6,854 | `21dc529ef6ba583612189a33602583c3862305bb464f779978fc197f970a1e18` | 0600 |
| mirror | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/signed/prefix/RESERVE-ADMISSION.json` | 2,056 | `0d5a7fb124b9b668dc6f8ce72f1e9f12eefe1039dc153da1cbcc53a357f436b6` | 0600 |
| mirror | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/signed/prefix/ROOT-CANDIDATE-RELEASE.json` | 1,992 | `bd2ba34f5af9cda1937ee2b4b01871fdc337ea7f145d5fdd230815ff086862a2` | 0600 |
| mirror | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/signed/prefix/ROOT-OWNED-VALIDATION.py` | 15,841 | `f59f558ae0dd1c48d3c2b13c492dc47f92da5bfc9d62871b2b502795c86879c4` | 0600 |
| mirror | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/signed/prefix/ROOT-OWNER-LAUNCH.json` | 1,202 | `df898d1a36acbe8c9170dbc3a7ee5e16450183a9532d96019b8547cb94e52a32` | 0600 |
| mirror | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/signed/prefix/UPSTREAM-INPUTS.json` | 3,572 | `2167ff4f06ad74409385d45619de2f2e1c14fb4f5cc37a583631e62aeaf51dc2` | 0600 |
| evidence_index | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/EVIDENCE-INDEX.json` | 18,262 | `b2aab4de0562ae75d26a40aa0c2d97efb88f9c738df1ebb53fbbe80d46df74f8` | 0600 |
| prefix_run | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/PREFIX-R17H-RESULT.json` | 98,832 | `bb6f655ee24fabdfa75e007bf4b414045cf3325e5dd1f1cc963f830e1c06d195` | 0600 |
| coordination_log | `docs/reviews/v25-m1-b1-r17h-coordination-2026-11-17.md` | 5,467 | `6501790b91a5cb4b059d9979ff4e16187dd1c097a47c7c05671da9c74dca96ba` | 0644 |

## 结构化域

### source

750 行、246,734,532 B、aggregate `1a68e6a05d6353754f694a33553959f1d76e0e81259dc5751c982848a4a390f9`、0 mismatch；46 文件 closure。相对 r17d 只有 `v25/vectors/v6/canonical/pg_numeric.json` 一行改变（111,715,893 B / `2eeb35b9…`），该 numeric vector 已包含在 aggregate 内。A1 从 raw bytes 重算了全部 750 行。

### qualification

A1 复核的 11 个 qualification pin 全部匹配：本域 7 个（formal capture、external identity、Python closure、qualification result/rebind、r17 external declaration、r17d frozen control handoff），加 r4 域 3 个、capacity 域 1 个，合计 11。qualification mtimes 均为 00:47Z；capture 为 112 行 closure、14-key environment。

### r4

`check_count=1`、`original_check_id=original_prior_A4_exact_function_bytes`；仅精确 named-function rebind，**不是** R4 suite，**不是** B1 acceptance。receipt 自身如此声明，A1 亦如此限定。

### capacity

三条 lane 的 reserve 与 live lane 相等：prefix `183,300,096`、full1 `2,478,190,592`、full2 `2,479,206,400`，`delta_R=0`；23 个 write site 均为 `call_exact` / `delta_R=0`（继承 A1 复核）。`R_unmaterialized` 是静态 reserve 数值，不是 launch gate，也不构成本次接受的执行许可。

### package

三个 package manifest：prefix 6,854 / `21dc529e…`，full1 6,833 / `299ba02f…`，full2 6,833 / `a1d7bfcd…`。`signed/prefix` 8/8 与 lane 文件逐字节相等、全部 0600；`MIRROR-R17H-SIGNED.json` 6,279 / `c79b7634…` 记录 `byte_identical=true` 与 `R17H_SIGNED_RECORD_MIRRORS_LANE`，`adds_references=false`。mirror 不使任何 pin 变为可解析的 live-lane 引用。

### controls

A1 记录的 post-review scope transition receipts：01:12:41Z signature（`SIGN-R17H-RESULT.json` 3,706 / `d2e9cbc6…`）、01:14:07Z reserve repair（`REPAIR-R17H-RESERVE-STAGE.json` 9,244 / `8b8ed80e…`）、01:14:44Z signed verify（`VERIFY-SIGNED-R17H-RECEIPT.json` 3,419 / `b824d820…`）、01:14:49Z admission-02（`ROOT-PREFIX-R17H-RELEASE-ADMISSION-02.json` 6,636 / `ae418e90…`）。这些是控制证据，不是本接受的对象；`lanes/prefix/PREPARE.py` 因为校验 coordination-log pin 而一并 pin。

### contract_rebind

**无 rebind。** 本接受不把 r17h 变成新的 forward 合同，也不改动 r17 既有 release contract。r17h 只在静态 substrate 范围内被接受；`source_aggregate` 契约位于已 pin 的 `lanes/prefix/LITERAL-SPEC.json` 内，属数据契约继承，不是 release-contract rebind。该域 `pins: {}`。新的 sealed forward revision 必须自带合同 rebind 与接受。

## 本接受解锁什么

在 r17h 上**没有任何 operational 解锁**：不授权 PREPARE，不授权 prefix / FULL1 / FULL2 execution，不授权 lane / prefix / B1 接受。唯一可引用的事实是：root 已接受 r17h 的**静态 substrate**。未来 r17i 或任何新的 sealed forward revision 必须自带独立审阅（新的 receipt）与**另行** root acceptance；本接受不能继承，也不能作为其 pre-approval。

## 仍然锁定

- FULL1 PREPARE 仍未解锁；full1 的 fixed release flags 未被本接受翻转。
- FULL1 / FULL2 execution 由本 act 锁定：没有签发任何 release。
- r17h prefix run 不被接受；single attempt 已消耗，retry 与 replacement 均禁止。
- signed prefix lane 与其 mirror 不被本接受接受。
- B1 仍 UNVERIFIED，M1 仍 INCOMPLETE；生产使用未授权。

## 已记录的限制（非阻断，按 A1 原文）

1. **`EVIDENCE-INDEX.json` 仍是 pre-repair。** 18,262 / `b2aab4de0562ae75d26a40aa0c2d97efb88f9c738df1ebb53fbbe80d46df74f8`，52 行仍固定 review-time prefix hashes，不含 `signed/`、`run-01/`、`preflight-01/` 条目；它未被重写，且**不得**重写。
2. **coordination-log pin 已 stale。** `lanes/prefix/UPSTREAM-INPUTS.json` 固定 1,596 / `eb18a76ae6e3671f05bfcb4441ebb166a0c936583ffa4717aa18dcc9163a7a68`；post-run append 后 live 文件是 5,467 / `6501790b91a5cb4b059d9979ff4e16187dd1c097a47c7c05671da9c74dca96ba`。`PREPARE.py:67` 与 `ROOT-OWNED-VALIDATION.py:33–34` 都校验该 pin，因此**任何 re-run 之前必须先做 signed re-binding**，不能用重写静态 index 的方式绕过。
3. **full1 的 release flags 仍为 false。** `UPSTREAM-INPUTS.json`、`ROOT-CANDIDATE-RELEASE.json`、`LANE-RELEASE-FIELD-CONTRACT.json` 中 `root_final_candidate_release=false`、`root_run_release=false`、`production_authorized=false`；本接受一个都没有 flip。
4. **full1 reserve 仍在 prelaunch。** `RESERVE-ADMISSION.stage=prelaunch_pending_independent_and_root`（full2 相同），`R_unmaterialized` 分别为 2,478,190,592 / 2,479,206,400。
5. **prefix opportunity 已消耗。** `PREFIX-R17H-RESULT.json` 记录 `status=PREFIX_FAILED`、exit 2、4,353.846 s、`timed_out=false`、`retry_authorized=false`，single attempt consumed；retry forbidden。
6. **B1 仍 UNVERIFIED，M1 仍 INCOMPLETE。** 静态接受不改变这两项。
7. **Checklist 低估了改动文件数。** checklist 说 3 个 prefix 文件变化，实际 8/8 全部改变；A1 已逐文件解释并重建，属 informational，不影响结论。

## 明确不授权

- 不授权 production；不授权 lane / prefix / signed-lane acceptance；不授权 B1 acceptance 或 M1 completion。
- 不授权 FULL1 / FULL2 PREPARE 或 execution；不翻转 full1 fixed release flags。
- 不授权 prefix retry / replacement / second attempt。
- 不授权创建或接受 r17i，也不授权任何新的 sealed forward revision。
- 不授权 PG、provider、carrier、launchd 或任何运行时动作。
- 不写 Git：无 commit、checkout、ref 或 index 写入；HEAD 与分支不变。
- 不重写 `EVIDENCE-INDEX.json`，不修改任何 signed 或静态证据。

## Git 与变更边界

本 act 只新建两个文件（本 Markdown 与同名 JSON，均 `O_CREAT|O_EXCL|O_WRONLY|O_NOFOLLOW`、mode 0600），未修改任何既有文件。HEAD 仍为 `324ca7396b7f72ce5de8555766162bed618a630f`，分支 `v25/m1-b1-closeout-2026-11-15`。
