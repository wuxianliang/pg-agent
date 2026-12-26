# V29 G6 preflight JS/TS 报告（G6-P0-A）

**日期：** 2026-12-26  
**任务：** G6-P0-A — JS/TS jco feasibility spike  
**任务书：** `docs/plans/v29-g6-preflight-subagent-tasks-2026-12-26.md` §1 与 G6-P0-A 任务卡  
**写集：** `v29/.scratch/g6-preflight/js/**`、`docs/reviews/v29-g6-preflight-js-report.md`  
**Verdict：** **NO-GO**（当前 G5 core ABI / WASI-off / zero-import / 资源上限 / Wasmtime 44.0.0 合同下，真实 JS/TS guest 不可行；不是工具缺失，也不是证据不足）

---

## 0. 结论摘要

本 spike 用真实 Node/npm/jco/componentizer/TypeScript 工具链，从源码构建了 JS 和 TS 两套 `preflight-step-v1` guest（`pgagent:fiber-core@1.0.0#fiber`，`step(input) = Ok(input || b":g6")`），并检查了 zero-import、WASI-off、resolved surface、embedded `pgagent:component` declaration、G5 资源上限、两轮 clean build 和真实 G5 admission/approval/execute_step/receipt 路径。

**结论为 NO-GO，且不是 INCONCLUSIVE：** 所有必需工具都可用，JS/TS 均从源码成功构建出真实 component；失败是当前 G5 合同与工具链的实测不兼容，而不是缺工具、缺依赖或无法证明。

决定性证据：

| 项 | 实测 | G5 上限 | 结果 |
|---|---:|---:|---|
| 最小真实 JS/TS component（QuickJS `--opt-size --sync`，含 declaration） | **973,588 bytes**（build-1 `ts-quickjs-opt-sync`） | 65,536 bytes | **超限 14.856×** |
| 最小 admission envelope（base64 artifact JSON） | **1,298,753 bytes** | 1,048,576 bytes（SQL envelope cap） | **超限 1.239×** |
| jco StarlingMonkey component（build-1 JS，含 declaration） | **11,315,915 bytes** | 65,536 bytes | **超限 172.667×** |
| jco QuickJS stub component（build-1 JS，含 declaration） | **1,483,322 bytes** | 65,536 bytes | **超限 22.634×** |
| StarlingMonkey 初始 table | **7,712 elements** | 1,024 elements | **超限 7.53×** |
| StarlingMonkey 初始 memory | **9,502,720 bytes** | 16,777,216 bytes | 静态满足 |
| QuickJS `--opt-size --sync` 初始 table / memory | **760 elements / 1,441,792 bytes** | 1,024 / 16,777,216 | 静态满足（但无法通过 component/envelope/Wasmtime 44） |

另外两个独立阻塞：

1. **Wasmtime 44.0.0 兼容性：** QuickJS 组件在 G5 同版本 Wasmtime 44.0.0 上不能编译/解析（async 变体缺 component-model async feature；sync 变体在 `wasm[11]::function[27]` 报类型验证错误）；StarlingMonkey 组件虽能编译，但在 G5 默认 table 上限下无法实例化，放宽 table 后调用 `step` 在 `cabi_realloc`（wasm function 3800）trap。相同字节在 wasm-tools 1.263.0 下 validate 通过，并在 Wasmtime 51.0.0 上正确返回 `input || ":g6"`（host-side 补充验证，不是 G5 执行）。
2. **构建不可复现：** 两轮独立 clean build（不同 round 目录、不同 npm cache/node_modules）的 6 个变体全部 bytes/digest 不一致；同一目录连续两次构建也不一致；`tsc` 输出本身一致，非确定性来自 jco/componentize 阶段。G6 的两轮 clean build 字节一致要求当前无法满足。

G5 正例控制（既有 1,177-byte echo component）在 disposable PostgreSQL 18.4 scratch 上完整跑通 admission → approval → build/attestation → CAS → 公开 `execute_step` → receipt，证明本 lane 的 G5 harness 有效；JS/TS 负例全部在 admission/approval 的 envelope 层被拒绝，公开 `execute_step` 返回 `executor_unwired`，不写 receipt。

**对 G6 正式 JS/TS pipeline 的建议：当前合同下不要进入 G6 正式 JS/TS 实现。** 若产品上必须保留 JS/TS，需要先做架构/用户拍板：提高 G5 component/envelope/table 上限、解决 Wasmtime 44 兼容性、并建立确定性的 componentization 路线。若这些变更不被接受，G6 的三语言范围必须显式重裁，不能静默缩减。

---

## 1. 基线 HEAD 与写集

| 项 | 值 |
|---|---|
| 任务书页眉基线 | `2e1b2da1` |
| 共享 `_shared/baseline.json` 的 `source_head` | `3b81981520a0caef444114a231864ca18797c013` |
| 本 lane 开始时实际 `git rev-parse HEAD` | `3b81981520a0caef444114a231864ca18797c013` |
| 本 lane 结束时实际 `git rev-parse HEAD` | `d8348ead009755a6846e793f8f506ab2717720f9`（`v29: research WASI 0.3 multilingual plugin harness`） |

**HEAD 漂移说明：** lane 开始后，并行工作（非本 lane）新增了 `d8348ead` 提交。该提交不在本 lane 写集内，没有修改本 lane 或 G5 受保护路径。本 lane 未 commit、未 push。

**写集：**

- `v29/.scratch/g6-preflight/js/**`
- `docs/reviews/v29-g6-preflight-js-report.md`

未写 `_shared/`、其他 lane、`v29/wasm/**`、`v29/tests/**`、`v29/migrations.py`、`v26/**`、`uv.lock`、shared `pgembed` prefix，未修改 G5 package/SQL/control/runner，未调用真实 provider，未连接真实/共享数据库。

保护路径检查（证据：`v29/.scratch/g6-preflight/js/evidence/baseline-and-scope.json`）：

```text
git diff --name-only HEAD -- v29/wasm                  -> 空
git diff --name-only HEAD -- v29/tests                 -> 空
git diff --name-only HEAD -- v29/migrations.py         -> 空
git diff --name-only HEAD -- v26                       -> 空
git diff --name-only HEAD -- uv.lock                   -> 空
git diff --name-only HEAD -- v29/.scratch/g6-preflight/_shared -> 空
find /Users/wxl/Projects/pgembed/src/pgembed/pginstall -name 'pgagent_wasm*' -> 空
```

G5 scratch 只在 lane 内创建 disposable PostgreSQL 18.4 集群（socket 为短路径 `/tmp/v29s-*`，由 harness 清理）；`cleanup_proof` 为 `destroyed=true, pg_ctl_returncode=0, postmaster_pid_absent=true, root_removed=true, socket_removed=true`。

---

## 2. 工具链与 integrity

完整锁定数据在 `v29/.scratch/g6-preflight/js/evidence/toolchain.json`；npm 全量锁定在 `v29/.scratch/g6-preflight/js/package-lock.json`（SHA-256 `246d20a953b947b082e9da3dd96ef92b2e791f98102a737c7ea3219c304dc476`，131,136 bytes）。所有 npm 安装均为 lane-local，未做全局安装；未找到本机已缓存的 jco/componentize-js，故从 `https://registry.npmmirror.com` 安装并逐包记录 integrity。

### 2.1 Host / G5 工具链

| 项 | 路径 | 版本 | SHA-256 / integrity |
|---|---|---|---|
| Node | `/Users/wxl/.nvm/versions/node/v24.23.0/bin/node` | **v24.23.0** | `894ae01870116658d6b7e55b0af48100b27f2929cd42a9da3b75be23efa7197e` |
| npm | `/Users/wxl/.nvm/versions/node/v24.23.0/bin/npm` | **11.21.3** | `8e5f6f3429f8cdbe693cdc29904e9d5a7b127a494bd15c804bd54c7403bfcbe7`（`bin/npm` 与 `npm-cli.js` 同 hash） |
| wasm-tools | `/opt/homebrew/bin/wasm-tools` | **1.263.0** | `74848fd45a5be18118995544470c1de5e7f3b68432cc23c609181f76e03b8ce6` |
| Rust / Cargo（G5 host build） | rustup 1.99.1 | `rustc 1.99.1 (58cf8f9c3 2026-10-13)` / `cargo 1.99.1 (5f94df478 2026-08-27)` | — |
| pgrx | G5 crate | **0.20.1** | — |
| Wasmtime（G5 host） | runtime manifest | **44.0.0** | `engine_fingerprint=36389dc81e7130f04b67baee5af0e83d62a995d524347f9c468727ee33c1f602`；`compiler_options_digest=2cef3cf6ed34cd0d1f3c85b0a2b0936e1eec29692faa72d3e2cce905dcd9a92f` |
| PostgreSQL（disposable scratch） | `/Users/wxl/Projects/pgembed/src/pgembed/pginstall` | **18.4**（`server_version_num=180004`） | — |
| G5 resolver | `v29/.scratch/g5-resolver-pin/gate-build/target/release/v29-dig-surface-resolver` | pinned | `d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb` |
| Wasmtime CLI（仅补充语义验证） | `/opt/homebrew/bin/wasmtime` | **51.0.0** | `eb3dfa564000cfea3cf6829b6c0834f2cc4bc3d90c240303ccfff0ab0868d896` |

### 2.2 JS/TS 构建工具链（lane-local）

| 包 / 工具 | 版本 | integrity（package-lock） |
|---|---|---|
| `@bytecodealliance/jco` | **1.44.0** | `sha512-dp3q3fETI0a8+DDcMozUCRtIQHgIkSrxXgAj6X4gTAEb9+H60K+BX/oOmVtXWeLcIt6DVXrCVqT8aFePinJ7pA==` |
| `@bytecodealliance/componentize-js` | **0.25.1** | `sha512-844PTjG1JK1iIanDOI5fa5MsHtmGwDTlF947Z3M0Z1Tg+VDd+BRa5vveUT6gi+oUuklCKjo3q5pSz8UrEOLE6g==` |
| `componentize-qjs` | **0.6.2** | `sha512-i00NX8QbASz0TLU1Ph6OnTzPqpLlubUVHcKsHH/JURBRzVqVR6eEkKL3CYBglJZYc5Ofrg23od01Ge4jfUz38Q==` |
| `@andreiltd/componentize-qjs-binding-darwin-arm64` | **0.6.2** | `sha512-WoGNMC4DhWJJ1wIzeSP5/2yb4/bctWjB7xB3N2soFqr/zXDf1VfPJ159n6atH+XgxYoEICaW4VQufFIizcOoXw==` |
| `typescript` | **7.0.2** | `sha512-8FYau96o3NKOhbjKi/qNvG/W5jhzxkbdm5sj9AbZ/5T5sWqn3hJgLfGx27sRKZWTvyzCP8dLRBTf5tBTSRVUNA==` |
| `@bytecodealliance/jco-transpile` | 0.26.0 | `sha512-aU8HcKdsyBwmSwqKAgfquYz7y8zkG/1ZyoApH1IzGEoWwsFtbRM7/ybTy4E5ArAbxDNJHVb7spXFJdNPbETUKQ==` |
| `@bytecodealliance/preview2-shim` | 0.29.0（嵌套 0.32.4） | `sha512-Lhr/...` / `sha512-fzaZ...` |
| `@bytecodealliance/preview3-shim` | 0.15.1 | `sha512-gDVvArG+...` |
| `@bytecodealliance/wizer` / `wizer-darwin-arm64` | 10.0.0 | `sha512-ziWmov...` / `sha512-dhZTWe...` |
| `@bytecodealliance/weval` | 0.5.2 | `sha512-qhmgDg...` |
| `@bytecodealliance/jco-std`（jco 嵌套） | 0.12.3 | `sha512-0T0Wxe...` |
| `binaryen` | 132.0.0 | `sha512-4Usg7y...` |
| `rolldown` | 1.6.0 | `sha512-H0C5vE...` |
| `unenv` | 2.0.0-rc.24 | `sha512-i7qRC...` |
| `oxc-parser` | 0.154.0 | `sha512-Gr/6fk...` |
| `es-module-lexer` | 1.7.0 | `sha512-jEQoCw...` |
| `typescript-compiler-api`（alias `typescript@6.0.3`） | 6.0.3 | `sha512-y2Tvux...` |
| `regexpu-core` / `mkdirp` / `commander` | 6.4.0 / 3.0.1 / 14.0.3 | `sha512-0ghuzq...` / `sha512-+NsyUU...` / `sha512-H+y0Jo...` |

完整 resolved/integrity 列表见 `package-lock.json` 与 `evidence/toolchain.json`；上表中 `sha512-...` 的省略写法只是本报告为排版缩写的占位，**完整 integrity 以 `package-lock.json` / `evidence/toolchain.json` 为准**（jco、componentize-js、componentize-qjs、QuickJS binding、TypeScript 已在上表给出完整值）。

### 2.3 JS engine / adapter artifacts

| 项 | 版本 / 来源 | 大小 | SHA-256 |
|---|---|---:|---|
| StarlingMonkey embedding（componentize-js 0.25.1 自带） | `@bytecodealliance/componentize-js@0.25.1` | 9,864,607 bytes | `241ba628850a3885b10996b359b454cbda580346a896086f53420b6b69069d66` |
| StarlingMonkey debug embedding | 同上 | 12,231,126 bytes | `80823ea1b8fc31494adff6395d0e63c600736fda35036c8835fa79e00531b007` |
| SpiderMonkey embedding splicer | componentize-js 0.25.1 | 160,232 bytes | `c7de77a24a389740b6e9ec9371de57781f7d60b9f36a448050979c16c0363d52` |
| QuickJS native binding（componentize-qjs 0.6.2） | `@andreiltd/componentize-qjs-binding-darwin-arm64@0.6.2` | 33,862,720 bytes | `e59915bea5044ff78870eacaac9435947453a55b93cfb0766a9eb5070dc452a3` |
| jco CLI | `@bytecodealliance/jco@1.44.0` | 28,675 bytes | `653a0bb7418cdf50eaae156a410151151219b37a0b30997c067f21ace410a79a` |

- StarlingMonkey 的 `wasm-tools metadata show` 记录：C11、Rust、C_plus_plus_14，clang `21.1.4-wasi-sdk`，rustc `1.88.0`。精确 engine 版本由 componentize-js 0.25.1 tarball integrity 与 embedding wasm SHA-256 锁定。
- QuickJS binding 内嵌字符串包含 `rquickjs-core 0.15.0` 与 `componentize-qjs`；README 标注 QuickJS (quickjs-ng)。精确 engine 版本由 componentize-qjs 0.6.2 tarball integrity 与 binding SHA-256 锁定。
- 这里的 "adapter" 指 jco componentize 的打包/适配依赖：`jco-transpile`、`preview2-shim`、`preview3-shim`、`wizer`、`weval`、`binaryen`、`rolldown`、`jco-std` 等，均已锁定。

---

## 3. 源码、构建配方与命令

### 3.1 源码

| 文件 | 内容 | SHA-256 |
|---|---|---|
| `v29/.scratch/g6-preflight/js/src/fiber.wit` | G5 expected WIT，`pgagent:fiber-core@1.0.0#fiber`，`export step: func(input: list<u8>) -> result<list<u8>, string>` | `03ee295b1c3d593e064eae1180acf58c052cee21f6a311bc47b1aef989cfde90` |
| `v29/.scratch/g6-preflight/js/src/guest.js` | JS guest：`step(input)` 返回 `input || [58,103,54]`（`:g6`），只用 `Uint8Array`，无 JSON、无随机性、无 WASI | `5082b5c7956553032770a2515aa015af35e0a1b2a83458647fba9678fadc9413` |
| `v29/.scratch/g6-preflight/js/src/guest.ts` | TS guest：同语义，`step(input: Uint8Array): Uint8Array` | `1c7e8aafcd4710009bcd71a3609cc898d65ffedcce66b50c945cdeee727ddda8` |
| `v29/.scratch/g6-preflight/js/src/tsconfig.json` | TypeScript 7.0.2 编译配置（ES2022/ES2022，strict，noEmitOnError） | `a5f614a78bb8178b217c4c00ff199903ef1b09d3a8cf04bead4d774ce15a038f` |

TS 路线为 `tsc 7.0.2` 编译 `guest.ts` → `out/ts-out/guest.js`，再交给 jco/componentize；两轮 `tsc` 输出相同（322 bytes，SHA-256 `8f8c47b823b6042b76fb7ae2d7de9eedc8b14b4cdb3f169fab65e4a443d94fa8`）。

**关于预构建 wasm / C/C++ 的边界：** JS/TS 的 guest 逻辑（`step`）来自本 lane 的 `guest.js` / `guest.ts` 源码；componentizer 内嵌的 StarlingMonkey（componentize-js 0.25.1）或 QuickJS（componentize-qjs 0.6.2）引擎是 jco 工具链的预构建 runtime，属于 JS/TS 工具链本身，不是预构建 guest component；本 lane 没有用 C/C++/C++20 guest 实现或既有 wasm component 代替 JS/TS guest。所有 component 均由本 lane 源码在本次 spike 中重新构建。

### 3.2 构建变体

每个 clean round 构建 6 个变体：

1. `js-starlingmonkey`：`jco componentize src/guest.js --wit src/fiber.wit --world-name fiber --disable all`
2. `ts-starlingmonkey`：`tsc` 后 `jco componentize out/ts-out/guest.js ... --disable all`
3. `js-quickjs-stub`：`jco componentize src/guest.js ... --backend qjs --backend-qjs-stub-wasi`
4. `ts-quickjs-stub`：`tsc` 后 `jco componentize out/ts-out/guest.js ... --backend qjs --backend-qjs-stub-wasi`
5. `js-quickjs-opt-sync`：`componentize-qjs --wit src/fiber.wit --world fiber --js src/guest.js --stub-wasi --opt-size --sync`
6. `ts-quickjs-opt-sync`：`componentize-qjs ... --js out/ts-out/guest.js --stub-wasi --opt-size --sync`

`--disable all`（StarlingMonkey）与 `--backend-qjs-stub-wasi` / `--stub-wasi`（QuickJS）用于关闭/替换 WASI；未启用 WASI、未增加 Node sidecar、未增加 G7 host import。

每个变体构建后，由 lane-local Python 脚本追加 G5 的 `pgagent:component` custom section（canonical declaration JSON，增加 257 bytes）：

```json
{"capabilities":[],"component":{"package":"pgagent:fiber-core","version":"1.0.0","world":"fiber"},"exports":["step"],"imports":[],"profile":"v29-wasm-admission-profile-v1","schema":"v29-wasm-admission-declaration-v1","schema_version":1}
```

### 3.3 命令与退出码

**两轮 clean round 的 npm 安装（lane-local）：**

```text
npm ci --ignore-scripts --registry https://registry.npmmirror.com \
  --cache v29/.scratch/g6-preflight/js/runs/build-1/npm-cache
  -> exit 0 (36,349 ms)

npm ci --ignore-scripts --registry https://registry.npmmirror.com \
  --cache v29/.scratch/g6-preflight/js/runs/build-2/npm-cache
  -> exit 0 (53,531 ms)
```

**两轮 clean round 的构建与检查（均在 round 目录内）：**

| 命令 | 退出码 |
|---|---:|
| `node_modules/.bin/tsc -p src/tsconfig.json --outDir out/ts-out` | 0（两轮） |
| `node_modules/.bin/jco componentize src/guest.js --wit src/fiber.wit --world-name fiber --disable all -o out/js-starlingmonkey.wasm` | 0（两轮） |
| `node_modules/.bin/jco componentize out/ts-out/guest.js --wit src/fiber.wit --world-name fiber --disable all -o out/ts-starlingmonkey.wasm` | 0（两轮） |
| `node_modules/.bin/jco componentize src/guest.js --wit src/fiber.wit --world-name fiber --backend qjs --backend-qjs-stub-wasi -o out/js-quickjs-stub.wasm` | 0（两轮） |
| `node_modules/.bin/jco componentize out/ts-out/guest.js --wit src/fiber.wit --world-name fiber --backend qjs --backend-qjs-stub-wasi -o out/ts-quickjs-stub.wasm` | 0（两轮） |
| `node_modules/.bin/componentize-qjs --wit src/fiber.wit --world fiber --js src/guest.js --stub-wasi --opt-size --sync -o out/js-quickjs-opt-sync.wasm` | 0（两轮） |
| `node_modules/.bin/componentize-qjs --wit src/fiber.wit --world fiber --js out/ts-out/guest.js --stub-wasi --opt-size --sync -o out/ts-quickjs-opt-sync.wasm` | 0（两轮） |
| `wasm-tools validate <base/declared component>` | 0（12 base + 12 declared，共 24 次） |
| `wasm-tools component wit <base component>` | 0（12 次） |

**G5 路径命令：**

```text
cargo +1.99.1 build --release --offline --locked --no-default-features --features pg18
  (cwd v29/wasm/pgagent_wasm; CARGO_TARGET_DIR=v29/.scratch/g6-preflight/js/runs/g5-host-build/target;
   RUSTFLAGS=-Clink-arg=-Wl,-undefined,dynamic_lookup;
   PGRX_PG_CONFIG_PATH=/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin/pg_config;
   CLANG_NO_DEFAULT_CONFIG=1; CARGO_INCREMENTAL=0; CARGO_NET_OFFLINE=true)
  -> exit 0 (2m45s); libpgagent_wasm.dylib SHA-256 e8b0a3369a21347ded542c8c5da80f98fe694b00466ffd6e3a6894eab368af91

.venv/bin/python v29/.scratch/g6-preflight/js/harness/g5_probe.py run-1
  -> exit 0; status=probe_completed; cleanup_proof ok
```

**探索性/失败路线（保留在 lane 中，不作为最终 clean build）：**

| 命令 / 场景 | 结果 |
|---|---|
| `jco componentize ... --backend qjs --disable all` | exit 1：`The --disable option is only supported by the starlingmonkey backend.` |
| `jco componentize ... --backend qjs`（未 stub WASI） | exit 0，1,462,445 bytes，outer world 有 18 个 WASI imports |
| `jco componentize ... --backend qjs --backend-qjs-stub-wasi` | exit 0，1,482,830 bytes，zero imports |
| `componentize-qjs ... --stub-wasi --opt-size --sync` | exit 0，973,369 bytes（explore）/ 973,406 bytes（build-1 base） |
| `jco opt out-js-qjs-opt_sync.wasm -o ... -- -Oz` | exit 1：wasm-opt 输入验证失败，未产出可用 component |
| `wasm-tools strip out-js-qjs-opt_sync.wasm -o ...` | exit 0，971,789 bytes（只减少 1,580 bytes；仍远超 65,536） |
| `wasmtime run --invoke 'step(...)' <component>`（Wasmtime 51.0.0，补充语义验证） | exit 0；6 个变体 × 空/ASCII/二进制 3 个输入 = 18/18 返回 `input || ":g6"` |

---

## 4. 两轮 clean build 结果

两轮 round 目录分别为 `v29/.scratch/g6-preflight/js/runs/build-1` 与 `v29/.scratch/g6-preflight/js/runs/build-2`，各自有独立 `node_modules`、`npm-cache`、`out`、`logs`；`npm ci` 均 exit 0；所有构建命令均 exit 0。两轮比较见 `v29/.scratch/g6-preflight/js/runs/clean-build-comparison.json`（SHA-256 `267617a12d338c60fc1edc050859e9dcf3ab99e06961c303b4465d01270bb798`）。

### 4.1 Round 1（build-1）

| 变体 | base bytes | base SHA-256 | declared bytes | artifact_digest（declared SHA-256） |
|---|---:|---|---:|---|
| `js-starlingmonkey` | 11,315,658 | `d783ee5d134554f433331b484c44a4219e1ff62963bc925537429116624490ac` | 11,315,915 | `4386f2765aae43ebb1cb2288baacda6ac8fb16787e3c80438571930ad2749670` |
| `ts-starlingmonkey` | 11,315,711 | `cf2521b0e70f8f18ab08fedff5605bc9a18cdb7415c7dc21ab239adea2852913` | 11,315,968 | `91fc82762a7252799e3dfa5a543cb8ba1f7c80557dabbaba3928f728774f13ee` |
| `js-quickjs-stub` | 1,483,065 | `674c253692ce7250688d77987b83f57c17b59725b9e663d0b5fa67935d10f87a` | 1,483,322 | `bb99ee004714944f3962a85bfcb5c4d5ef5e50043844f95ae43f643900144175` |
| `ts-quickjs-stub` | 1,482,813 | `86a39d7ad4832fa155f479eec9bdcfb4b155a32d9df4812fe051056c710fd330` | 1,483,070 | `2751d4773ddf6b4e4a3a84904fdd28dc5649c0ac103efed28857b8f392340652` |
| `js-quickjs-opt-sync` | 973,406 | `d44adbe62ea73e2372bd165d3fde9c5ee0f31f5f938809941972ad08d5d2bdbd` | 973,663 | `fc7ef59037d6ea76c9165ff303682b20101ffee595cfa1254276a9315f370682` |
| `ts-quickjs-opt-sync` | 973,331 | `eef7d1989e99b8c49d56877389be1259edbfb472c9d8c27b64eeedf92d9c4a29` | 973,588 | `071b519cd38ca7fd6af0d899101753d709a5a6f612815bb9245ea82a9dc9f3bf` |

### 4.2 Round 2（build-2）

| 变体 | base bytes | base SHA-256 | declared bytes | artifact_digest（declared SHA-256） |
|---|---:|---|---:|---|
| `js-starlingmonkey` | 11,315,597 | `88fdd3720daa28b69b41e8ea8fdd8c2cf5594aca0fc7cbd7046c9cff27bd7090` | 11,315,854 | `a8c2ba837ef90d5e04366dcfda6491c31feada80b51cce3a8e6e97f7a96ba764` |
| `ts-starlingmonkey` | 11,315,769 | `dafe45e8c55cf857d4c9d7bf360483cb85318fd7e560c23607bd36868db8aa26` | 11,316,026 | `1348751e0bc610a74200ab923cf542b92a4cb9cc3ceaff0840113091cc39c77f` |
| `js-quickjs-stub` | 1,483,023 | `f2376b864f7e83bbec6a593fb5f7d094a9da00899c913ef5213425b1fa8fb9c7` | 1,483,280 | `333050cfee8b87c918af04729b1be6a2fe5afb72f43d48aeb2319e63929ec69e` |
| `ts-quickjs-stub` | 1,482,617 | `5d95f38c4930bf89b124b6486b27e3f54347f17085f5f28524c3ef3e4ab20755` | 1,482,874 | `1b0700fabf0e29f30fa9b6f1e35c368284a611606eeeb9bffd1299b0140e680e` |
| `js-quickjs-opt-sync` | 973,401 | `cd15d697fe4ee050538e85527ee2b781c120befdb26d01138550a042c0e1900e` | 973,658 | `0a845f6c7f2bde4fb70ccf719f2816488cc34f206577d4ea1b2f53ba0f828989` |
| `ts-quickjs-opt-sync` | 973,672 | `529055b2c6149dda9055ae7f03093e7a466248a3300f1a93671047c076118e84` | 973,929 | `cc503831381c81005bfe0b78c1a11bf480c26968e2b7320fabb98abddc5aca67` |

### 4.3 比较结果

**6/6 变体全部不一致：base bytes、base SHA-256、declared bytes、artifact_digest 均不匹配。** 差异不是只出现在末尾 custom section；component 内部也有大量差异。`evidence/clean-build-diff.json` 的量化：

| 变体 | build-1 bytes | build-2 bytes | 公共前缀差异字节数 | 差异区间数 | 尾部长度差 | 相同？ |
|---|---:|---:|---:|---:|---:|---|
| `js-starlingmonkey` | 11,315,658 | 11,315,597 | 2,055,797 | 275,690 | 61 | 否 |
| `ts-starlingmonkey` | 11,315,711 | 11,315,769 | 2,063,481 | 293,794 | 58 | 否 |
| `js-quickjs-stub` | 1,483,065 | 1,483,023 | 1,246,715 | 60,526 | 42 | 否 |
| `ts-quickjs-stub` | 1,482,813 | 1,482,617 | 1,254,031 | 58,194 | 196 | 否 |
| `js-quickjs-opt-sync` | 973,406 | 973,401 | 764,166 | 46,190 | 5 | 否 |
| `ts-quickjs-opt-sync` | 973,331 | 973,672 | 908,651 | 44,372 | 341 | 否 |

同一目录、同一 `node_modules`、同一源码、同一命令连续两次构建（只改输出文件名）也不一致：`runs/repro-check/repro-evidence.json`（SHA-256 `235844556e79398b58a814f34d405e774b77b0bb04bd9db72e3f652302368656`）记录：

- `js-starlingmonkey`: 11,315,699 (`ef742099...`) vs 11,315,673 (`b1c2431a...`)；
- `js-quickjs-opt-sync`: 973,607 (`10bcdf7b...`) vs 973,299 (`b3d27408...`)。

`tsc` 输出两轮一致（`8f8c47b8...`），因此非确定性在 jco/componentize-js/componentize-qjs 的 componentization 阶段（Wizer snapshot / engine 初始化状态），不是 TypeScript 编译。**两轮 clean build 字节/digest 一致这一 G6 GO 退出条件不满足。**

---

## 5. Component 检查

### 5.1 Zero-import / WASI-off / resolved surface / declaration

所有 6 个变体（两轮共 12 个）均满足：

- `wasm-tools validate <component>`：exit 0（base 与 declared 均通过）。
- `wasm-tools component wit <component>`：outer world 为

  ```wit
  package root:component;

  world root {
    export step: func(input: list<u8>) -> result<list<u8>, string>;
  }
  ```

  **imports 为空**，**exports 只有 `step`**，与 G5 expected WIT 的 world surface 一致；WASI 未出现在 outer component imports 中。
- 已追加唯一的 `pgagent:component` custom section，declaration JSON 为 canonical（`json.dumps(separators=(",",":"), sort_keys=True)` 回编码一致），长度 257 bytes（含 section header/name/data）；`wasm-tools component wit` 与 `validate` 均不受影响。
- G5 `admission.inspect()`：所有 12 个 declared component 均抛 `AdmissionReject(reason="binary_size_limit")`。
- G5 pinned resolver（`--mode admit-core --embedded require --expected-wit ... --world fiber`）：所有 12 个均 `status=rejected`，`reason_code=input_too_large`，`detail="input exceeds cap 65536; artifact digest omitted"`（probe 记录 rc=2；canonical payload 未写出）。

### 5.2 尺寸与 admission envelope

| 变体（build-1 declared） | component bytes | 相对 65,536 | admission envelope bytes | 相对 1,048,576 |
|---|---:|---:|---:|---:|
| `js-starlingmonkey` | 11,315,915 | 172.667× | 15,088,521 | 14.390× |
| `ts-starlingmonkey` | 11,315,968 | 172.668× | 15,088,593 | 14.390× |
| `js-quickjs-stub` | 1,483,322 | 22.634× | 1,978,397 | 1.887× |
| `ts-quickjs-stub` | 1,483,070 | 22.630× | 1,978,061 | 1.886× |
| `js-quickjs-opt-sync` | 973,663 | 14.857× | 1,298,853 | 1.239× |
| `ts-quickjs-opt-sync` | 973,588 | **14.856×（最小）** | **1,298,753** | **1.239×（最小）** |

build-2 同样全部超限（见 `evidence/envelope-sizes.json`）。**最小真实 JS/TS component 仍是 65,536 上限的 14.856 倍；最小 admission envelope 仍是 1 MiB 上限的 1.239 倍。**

---

## 6. 真实 G5 路径结果

### 6.1 Harness、host library 与 scratch

- G5 extension 从当前 `v29/wasm/pgagent_wasm` 源码重新构建到 lane-local target（`runs/g5-host-build/target/release/libpgagent_wasm.dylib`），exit 0，SHA-256 **`e8b0a3369a21347ded542c8c5da80f98fe694b00466ffd6e3a6894eab368af91`**（13,347,632 bytes）。
- 共享 `v29/.scratch/g5-executor-wp1/package/.../pgagent_wasm.dylib` 的 SHA-256 为 `c1c36d611ecc97771dc423d94c916290e08dcd2a6facb0587bfa0bfd24a2d0ee`；本 lane 没有修改它。probe 通过 `migrations._stage_g5_executor_extension` 复制 pinned SQL/control 到 disposable install dir，再把 lane 新构建的 library 覆盖到该 scratch install dir；staged library SHA-256 与 lane build 一致。
- disposable PostgreSQL 18.4 scratch：`server_version=PostgreSQL 18.4 ... 180004`；applied versions `[1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]`；expected contract 注册 `committed`；CAS root GUC 已设置；loader/migration/executor 角色按 G5 测试相同方式创建；`v29_cordis.requests` 前后均为 0。
- cleanup proof：`destroyed=true, pg_ctl_returncode=0, postmaster_pid_absent=true, root_removed=true, socket_removed=true`。

### 6.2 正例控制（既有 1,177-byte echo component）

| 项 | 结果 |
|---|---|
| component | `v29/.scratch/g5-executor-wp4/guests/echo.declared.wasm`，1,177 bytes，SHA-256 `f2b75bac844afd2bf571da53ea8764480e665296efb2f2cd57df714019f093b8` |
| resolver | rc 0，surface digest `b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334`（与 expected surface 一致） |
| admission | `disposition=committed`，`admission_id=091edf85-0bdf-5bd6-bc9f-805b399e968f`（与 `admission_id(CONTEXT, artifact_digest, CONTRACT_ID)` 一致） |
| approval | `disposition=committed`，`approval_id=2bf78c80-0d2f-5341-a984-54403188c5ff`，`grant_seq=1` |
| build / attestation | `build_id=56842719-9d1e-5fdb-a1f9-12ecf6709a4f`；attestation 已插入 |
| CAS | component `cas/f2/f2b75b...`（1,177 bytes，0600）；cwasm `cas/6d/6d8ec6...`（51,872 bytes，0600） |
| 公开 `pgagent_wasm.execute_step(bytea)` | `disposition=ok`，`entered=1`，`output_b64=ZzYtcHJlZmxpZ2h0LWNvbnRyb2w=`（即 `g6-preflight-control`，与输入相同），`step_execution_id=01e6d231-57be-43fe-8aeb-0fb1d71b682d` |
| receipt | `outcome=ok`，`fuel_limit=1,000,000,000`，`fuel_consumed=383`，`input_commitment=output_commitment=9fda33f8b46607675c168730042efe0d20df80a058bb5df6619497293413de94`，`abi_coordinate=pgagent:fiber-core@1.0.0#fiber` |
| receipt 计数 | 运行前 0 → 运行后 1 |

正例证明本 lane 的 G5 admission/approval/build/attestation/CAS/execute_step/receipt harness 工作正常。

### 6.3 JS/TS 负例（两轮 × 6 变体 = 12 个）

对每个 declared component 依次执行：Python `inspect()`、pinned resolver `admit-core`、SQL `artifact_admit`（两次，第二次验证 replay）、SQL `wasm_artifact_approve_for_execution`、CAS put、native `_execute_step_native`、公开 `execute_step`、receipt 计数。**12/12 的结果一致：**

| 阶段 | 结果（12/12） | 说明 |
|---|---|---|
| Python `inspect()` | `AdmissionReject(reason="binary_size_limit")` | 65,536-byte helper 上限 |
| G5 pinned resolver | `status=rejected, reason_code=input_too_large`, rc=2 | resolver 的 65,536 input cap；未写出 canonical payload |
| SQL `artifact_admit` 第一次 | `disposition=refused, reason_code=malformed_envelope` | canonical envelope 超过 1,048,576 bytes；在 component-size 检查之前被拒绝 |
| SQL `artifact_admit` 第二次（replay） | `disposition=refused, reason_code=malformed_envelope` | 同上 |
| SQL `wasm_artifact_approve_for_execution` | `disposition=refused, reason_code=malformed_envelope` | execution envelope 同样超过 1 MiB；未到达 admission-binding 检查 |
| native `_execute_step_native` | `disposition=refused, reason_code=catalog_conflict, entered=0` | 没有 admission/artifact/build 行 |
| 公开 `pgagent_wasm.execute_step(bytea)` | `disposition=refused, reason_code=executor_unwired` | 公开入口对非 ok native 结果的 fail-closed mask |
| receipt | 运行前后不变（1 → 1） | 只有正例 echo 的 receipt |
| CAS put | 成功，文件 mode 0600，SHA-256 与 artifact_digest 一致 | CAS 能存字节，但没有 admission 引用 |

**为什么 SQL admission 是 `malformed_envelope` 而不是 `binary_size_limit`：** G5 `artifact_admit` 的 envelope 总长上限是 1,048,576 bytes；最小 JS/TS declared component 的 canonical envelope 已是 1,298,753 bytes（1.239×），所以 SQL 在解码 artifact 前就拒绝。SQL 的 `octet_length(raw) > 65536 -> record_rejection('binary_size_limit')` 分支没有被执行到；同一 65,536 上限由 `admission.inspect()` 与 pinned resolver 独立执行并已返回 `binary_size_limit` / `input_too_large`。因此即使只提高 envelope 上限，component 仍会在 65,536-byte 检查处被拒绝；必须同时提高 component 上限。

**计数汇总：**

- 负例 component：12 个（2 rounds × 6 variants）。
- `artifact_admit` 调用：24 次（12 首次 + 12 replay），全部 `malformed_envelope`。
- `wasm_artifact_approve_for_execution` 调用：12 次，全部 `malformed_envelope`。
- native `_execute_step_native`：12 次，全部 `catalog_conflict`，`entered=0`。
- 公开 `execute_step`：12 次，全部 `executor_unwired`。
- JS/TS 新增 receipt：0；JS/TS 新增 rejection 行：0（因 envelope 层被拒）；最终 DB：`artifact_admissions=1`（仅 echo）、`artifact_admission_rejections=0`、`step_receipts=1`（仅 echo）。
- build/attestation：JS/TS 未到达；没有伪造 admission/approval/build/attestation 行。正例 echo 已证明该路径可用。

---

## 7. 资源上限实测

### 7.1 静态资源与 G5 上限

数据来源：`wasm-tools print`（build-1 base components，page=65,536 bytes）与 `evidence/static-resources.json`。

| 项 | G5 上限 | `js/ts-starlingmonkey` | `js/ts-quickjs-stub` | `js/ts-quickjs-opt-sync` | 结果 |
|---|---:|---|---|---|---|
| component bytes | 65,536 | 11,315,658 / 11,315,711 | 1,483,065 / 1,482,813 | 973,406 / 973,331 | **全部超限**（14.86×–172.67×） |
| admission envelope | 1,048,576 | 15,088,521 / 15,088,593 | 1,978,397 / 1,978,061 | 1,298,853 / 1,298,753 | **全部超限**（1.239×–14.39×） |
| guest memory（初始） | 16,777,216 | 9,502,720（145 pages） | 1,441,792（22 pages） | 1,441,792（22 pages） | 静态均满足；运行时未测 |
| table（初始） | 1,024 | **7,712** | 729 / 23 / 7 | 760 / 21 / 7 | StarlingMonkey **超限**；QuickJS 静态满足 |
| fuel | 1,000,000,000 | 未测得 | 未测得 | 未测得 | 无法在 G5 上进入实例化；见 §7.2 |
| input | 1,048,576 | — | — | — | 正例 echo 未超限；JS/TS 未到达 |
| output | 1,048,576 | — | — | — | 语义 `input || ":g6"` 在 input > 1,048,573 时会超出 output 上限 |
| depth | 1 | — | — | — | 正例 echo 使用 depth=1 通过；JS/TS 未到达 |

**Input/output 边界观察（共享限制，非 JS/TS 特有）：** `step(input) = Ok(input || b":g6")` 使输出比输入多 3 bytes。G5 input/output 上限均为 1 MiB，因此 input 最大只能到 **1,048,573 bytes** 才能保证 output 不超过 1 MiB；G5 的 CBOR envelope 1 MiB 总上限会更早约束大输入（C17 报告已记录 1,048,573-byte golden case 被 envelope 层拒绝）。G6-P0-E / G6 正式 corpus 应把这两个边界一起考虑。

### 7.2 Wasmtime 44.0.0（G5 host 同版本）兼容性

本 lane 在 `harness/wasmtime-probe` 中用 **Wasmtime 44.0.0**、与 G5 `runtime.rs` 相同的配置（component-model、fuel、epoch、Cranelift、`signals_based_traps(false)`、`macos_use_mach_ports(false)`、`max_wasm_stack=524,288`）实例化 build-1 components；这是补充资源/兼容性测量，不替代 G5 executor 路径。G5 的 `wasmtime` dependency 使用 `default-features=false, features=["runtime","cranelift","component-model"]`，因此 **没有** `component-model-async`、`gc`/`function-references` 等 feature。实测：

| 变体 | Wasmtime 44 结果 |
|---|---|
| `js/ts-starlingmonkey` | 编译成功；默认 table=1,024 下 `instantiate_error: table minimum size of 7712 elements exceeds table limits`；`max_memory_desired=9,502,720`，`max_table_desired=7,712`。把 probe table 上限临时提高到 8,192（仅诊断，不是 G5 放宽）后实例化成功，但调用 `step` 在 wasm backtrace `wasm function 3800`（`cabi_realloc`）trap，`fuel_consumed=0`。 |
| `js/ts-quickjs-stub`（jco `--backend qjs --backend-qjs-stub-wasi`） | `compile_error: failed to parse WebAssembly module: waitable.join requires the component model async feature`（offset 0x162af3 / 0x1629f7）。 |
| `js/ts-quickjs-opt-sync`（`--opt-size --sync`） | `compile_error: failed to compile: wasm[11]::function[27]: WebAssembly translation error: Invalid input WebAssembly code at offset 883: type mismatch: expected i32 but nothing on stack`。 |
| `js/ts-quickjs` 非 opt、async（`--stub-wasi`） | `waitable.join requires the component model async feature`（offset 0x162a08）。 |
| `js/ts-quickjs` opt、async（`--opt-size`） | `context.get requires the component model async feature`（offset 0xeb85d）。 |
| `js/ts-quickjs` 非 opt、sync（`--stub-wasi --sync`） | 同样在 `wasm[11]::function[27]` offset 883 报类型验证错误。 |

后三行（非 opt async、opt async、非 opt sync）是探索性变体；最终 clean build 只包含 `js/ts-quickjs-stub`（非 opt async）与 `js/ts-quickjs-opt-sync` 两个 QuickJS 变体。

**Wasmtime 44 config 默认值（probe `--config`，完整输出在 `evidence/wasmtime-44-config-defaults.txt`）：** `wasm_component_model=true`，`wasm_cm_async=false`，`wasm_cm_async_builtins=false`，`wasm_function_references=false`，`wasm_gc=false`，`wasm_stack_switching=false`，`wasm_tail_call=true`，`wasm_multi_memory=true`，`wasm_memory64=true`，`wasm_extended_const=true`，`wasm_simd=true`。G5 的 Cargo feature 集不包含 `component-model-async`，所以 async 变体在 G5 上无法通过 feature 开关启用；sync 变体虽不要求 async，但 Wasmtime 44 的旧 validator 仍拒绝该字节序列。

**wasm-tools 1.263.0 与 Wasmtime 51.0.0 对照：** 所有 6 个变体在 `wasm-tools validate` 下 exit 0；用 Wasmtime 51.0.0 CLI 执行 `step`，空输入、`hello`、二进制 `[0,255,65]` 三种输入均返回 `input || ":g6"`（例如 `ok([104,101,108,108,111,58,103,54])`），18/18 通过。这证明 guest 源码语义正确，失败点是 G5 host 的 Wasmtime 44.0.0 兼容性/资源上限，而不是 guest 逻辑。

**fuel 结论：** JS/TS guest 在 G5 上因 component/envelope/table/Wasmtime 44 问题无法进入实例化或调用，**G5 口径的 fuel 消耗未测得**；正例 echo 消耗 383 / 1,000,000,000。StarlingMonkey 在临时放宽 table 后于 `cabi_realloc` trap，`fuel_consumed=0`，不能作为有效 fuel 测量。这是一个残余未知项；由于 size/envelope/table/Wasmtime 44/determinism 已经是决定性 NO-GO，fuel 未测不改变 verdict，但若未来放宽上限，必须重新在 G5 上实测 JS/TS 的 fuel/memory。

---

## 8. 替代路线评估

1. **jco QuickJS backend（已评估，最佳情况）**：`componentize-qjs` 0.6.2 + `--stub-wasi --opt-size --sync` 产出 973,588 bytes（含 declaration），zero imports、outer surface 正确、语义在 Wasmtime 51 上正确。但仍超出 component 上限 14.856×、超出 envelope 上限 1.239×、在 Wasmtime 44 上不能编译、且构建不可复现。**不是合格替代路线。**
2. **jco 默认 StarlingMonkey（已评估）**：11,315,915 bytes，table 7,712，zero imports，Wasmtime 44 可编译但在默认 table 上限下不能实例化，放宽后 runtime trap。**不可行。**
3. **jco `--backend perry`**：jco 1.44.0 提供该 backend，但 `@perryts/perry` 自述为 “Native TypeScript compiler. Compiles TypeScript source directly to native executables via LLVM.” 它是 **LLVM-based 且仅 TS**，不符合任务要求的“非 LLVM JS/TS 路线”，也未提供 JS。未构建。
4. **AssemblyScript**：是 TS-like 语言，不是 TypeScript 本身，也不覆盖 JS；其 wasm 路线不能同时满足 JS 和 TS guest 要求。未作为合格替代。
5. **Porffor 等非 LLVM JS→Wasm 编译器**：目前没有 WIT/component-model 适配器，只有 JS 侧，且需要自建 canonical ABI 包装；不构成完整的 JS+TS 三语言方案。未在本次 timebox 内评估；即使能缩小 JS 输出，也无法同时解决 TS、component-model adapter 与 G6 两轮 clean build 复现问题。

**结论：** 没有找到一个合格的、非 LLVM 的 JS/TS 替代路线能避开“必须嵌入 JS 引擎”带来的 0.97–11.3 MB component 体积问题。最佳情况 QuickJS opt-size+sync 已经是当前 G5 component 上限的 14.856 倍。

---

## 9. 剩余阻塞与需拍板项

| # | 阻塞/决策 | 当前实测 | 最小必要变更 / 需拍板内容 |
|---|---|---|---|
| 1 | **G5 component 字节上限 65,536** | 最小真实 JS/TS component 973,588 bytes（14.856×）；默认 StarlingMonkey 11,315,915 bytes（172.667×） | 若选 QuickJS opt-size+sync，至少提高到 ~1,000,000 bytes（含 declaration 与余量）；若选 jco 默认 QuickJS stub，至少 ~1,600,000；若选 StarlingMonkey，至少 ~12,000,000。G5 文件冻结，需架构/用户拍板，preflight 不放宽。 |
| 2 | **G5 admission/approval envelope 1,048,576 bytes** | 最小 envelope 1,298,753 bytes（1.239×） | 至少提高到 ~1,400,000 bytes；或把 admission API 改为 CAS digest/引用式，不再把 base64 artifact 放进 1 MiB JSON envelope。涉及 G5 SQL/API 变更，需拍板。 |
| 3 | **Wasmtime 44.0.0 兼容性** | QuickJS async 需 component-model-async（G5 未启用/未编译）；QuickJS sync 在 Wasmtime 44 报 validator 类型错误；StarlingMonkey 在 Wasmtime 44 调用 `step` 时于 `cabi_realloc` trap | 升级 G5 的 Wasmtime 或启用/编译所需 feature，或选择/构建一个目标 Wasmtime 44 的 componentizer；这是 G5 host 冻结面变更，需拍板。 |
| 4 | **G5 table 上限 1,024** | StarlingMonkey 初始 table 7,712（7.53×）；QuickJS opt-size+sync 静态 760（满足） | 若选 StarlingMonkey，至少提高到 7,712；若选 QuickJS，table 上限可保持 1,024（但仍有 #1/#2/#3/#5）。 |
| 5 | **两轮 clean build 字节一致** | 6/6 变体不一致；同目录重复 2/2 不一致；`tsc` 输出一致 | 需要确定性的 componentization：定位 jco/componentize-js/componentize-qjs 中 Wizer snapshot/engine 初始化的非确定性来源，或改用可复现的构建路线。当前工具链不能直接满足 G6 要求。 |
| 6 | **G5 口径 fuel / 运行时 memory 未测** | 因 admission 拒绝/Wasmtime 44 不能编译或 trap，未测得；正例 echo fuel=383 | 在解决 #1–#3 后，用真实 G5 executor 重新实测 QuickJS/StarlingMonkey 的 fuel、运行时 memory、table growth；在此之前不能宣称满足 fuel 预算。 |
| 7 | **input/output 1 MiB 与 `:g6` 后缀** | `input || ":g6"` 使 output 比 input 多 3 bytes；input > 1,048,573 时 output 超 1 MiB；G5 CBOR envelope 1 MiB 更早约束 | G6-P0-E / G6 corpus 需把最大正例 input 限制在 1,048,573 bytes 以内（或明确调整 output/envelope 上限）。这是跨语言共享限制，不是 JS/TS 特有。 |
| 8 | **G6 三语言范围** | 当前合同下 JS/TS 不可行 | 若 #1–#5 不做，G6 不能把 JS/TS 作为第三语言；必须显式重裁语言集，不能静默缩减。 |

---

## 10. 是否触碰保护路径

**没有。** 本 lane 只写：

- `v29/.scratch/g6-preflight/js/**`（lane 源码、构建、证据、harness）
- `docs/reviews/v29-g6-preflight-js-report.md`（本报告）

验证：

- `git diff --name-only HEAD -- v29/wasm v29/tests v29/migrations.py v26 uv.lock v29/.scratch/g6-preflight/_shared` 全部为空。
- 共享 `/Users/wxl/Projects/pgembed/src/pgembed/pginstall` 下没有 `pgagent_wasm*` 文件；本 lane 没有写 shared prefix。
- 没有修改 G5 package/SQL/control、`v29/wasm/**`、`v29/tests/**`、G0/G5 冻结文件、`_shared/`、其他 lane、`v26/**`、`uv.lock`。
- 没有 commit、没有 push。
- 没有调用真实 provider；没有连接真实/共享数据库。所有数据库操作都在 lane 内 disposable PostgreSQL 18.4 scratch；socket 目录为 harness 创建的短路径 `/tmp/v29s-*`，已由 `cluster.destroy()` 清理。
- HEAD 从 `3b819815` 漂移到 `d8348ead` 是并行工作的外部提交，不是本 lane 的行为。

---

## 11. 对 G6 正式 JS/TS pipeline 的建议

1. **当前不要进入 G6 正式 JS/TS 实现。** 本 spike 的 NO-GO 是当前 G5 合同（component 65,536、envelope 1 MiB、table 1,024、Wasmtime 44.0.0）与 jco 1.44.0/componentize-js 0.25.1/componentize-qjs 0.6.2 的实测不兼容；不是可以通过“换一个 npm 版本”或“加大一点 build 内存”解决的小问题。
2. **若产品要求保留 JS/TS，先做架构变更决策：**
   - 提高 G5 component bytes、admission/approval envelope bytes、必要时 table elements；
   - 解决 G5 Wasmtime 44.0.0 对 component-model async / 新 validator 的兼容性（升级 host 或选择目标 Wasmtime 44 的 componentizer）；
   - 选定一个确定性 componentization 路线，证明两轮 clean build 字节一致。
3. **如果上述变更被接受，最小候选路线是 QuickJS `--opt-size --sync`：** component ~973,588 bytes（需上限 ≥~1,000,000），envelope ~1,298,753 bytes（需上限 ≥~1,400,000 或 CAS 引用式 API），table 静态 760（可保持 1,024），memory 初始 1,441,792 bytes（<16 MiB）；但必须先解决 Wasmtime 44 兼容性（当前 sync 变体在 Wasmtime 44 validator 失败）和确定性。StarlingMonkey 需要 ≥~12 MB component、≥7,712 table，并解决 Wasmtime 44 runtime trap，代价明显更大。
4. **G6 三语言方案影响评估：**
   - **工具链复杂度：** JS/TS 引入 Node/npm、jco、componentize-js（StarlingMonkey，npm 包解包约 77 MB）或 componentize-qjs（33.8 MB native binding）、TypeScript、Wizer/Weval/Binaryen 等大量依赖与平台特定 native binding；CI 需要精确 pin + integrity + 多平台验证。它与 G5 host 的 Rust/pgrx 工具链是两套生态。
   - **component 尺寸：** 0.97 MB–11.3 MB，无法放入当前 64 KiB G5 合同；每个 component 都内嵌 JS 引擎（不能共享引擎），尺寸是结构性成本。
   - **初始化预算：** G5 executor 每次调用新建 Store/Instance；QuickJS 静态每实例 ~1.375 MiB memory + 760 table，StarlingMonkey ~9.06 MiB memory + 7,712 table；fuel 在 G5 上未测。Wizer 预初始化只降低 JS 初始化，不消除每实例引擎内存/table 成本。
   - **CI 复现性：** 当前 jco 路线两轮 clean build 不一致，且同目录重复也不一致；必须先解决确定性，否则 G6 的 byte-identical clean build gate 无法通过。
5. **建议 G6-INT 把本任务记为 NO-GO，并把 #1–#5 作为 G6 正式 deep plan 的前置决策项。** 若用户/架构决定不提高 G5 限制，则应显式重裁 G6 语言集；不要用放宽 preflight 限制或静默缩减语言集的方式推进。

---

## 12. 证据索引与 digest

所有路径相对 `v29/.scratch/g6-preflight/js/`；完整清单（64 files）在 `evidence/manifest.json`，其 SHA-256 为 `b9f951326b27c752b725fc96800ad6421c6e126513090da0412b784804c5e1d6`（11,003 bytes）。

| 证据 | 路径 | SHA-256 / 说明 |
|---|---|---|
| 工具链锁定 | `evidence/toolchain.json` | `6cf5187c08c99ac68fd81799d4dcb82c8bbf46ec833dfa0c9bbfc81680be5ca4` |
| 基线与保护路径 | `evidence/baseline-and-scope.json` | `f08d383bf5b609b83fabee9ac54b934c01cb7d0d82a909da91697505293d1fe8` |
| 两轮 clean build 比较 | `runs/clean-build-comparison.json` | `267617a12d338c60fc1edc050859e9dcf3ab99e06961c303b4465d01270bb798` |
| 两轮字节差异量化 | `evidence/clean-build-diff.json` | `dac68400a857c04a6599fbab95990484f7950778a39e97955afe1f3c1695627b` |
| 同目录重复构建 | `runs/repro-check/repro-evidence.json` | `235844556e79398b58a814f34d405e774b77b0bb04bd9db72e3f652302368656` |
| admission envelope 尺寸 | `evidence/envelope-sizes.json` | `0d8f207294f08999cafa64eb48d47dcdeccd9b8a52403c61b4fd9840093e30a2` |
| 静态 memory/table | `evidence/static-resources.json` | `3f6f132ca452f34661aa7ecd717ef54ef6a52426610fd6f765618d7063ab7079` |
| Wasmtime 44 资源/兼容性 probe | `evidence/resource-probe.json` | `c6c368088b4ab0e1854212d64a9c8e1656a7a6b32d3f09b5b3925b3d3c58d0db` |
| Wasmtime 44 config 默认值 | `evidence/wasmtime-44-config-defaults.txt` | `305e8fda6da767293fc898a66c7a1b2ef14cd2f707efbede032c458dc7e990ef` |
| 尺寸/G5 拒绝分析 | `evidence/size-analysis.json` | `32b8368d95493800c7581370d97a08588f26ab96ba4ad7c0cc17013d8eefd41f` |
| 真实 G5 probe 证据 | `runs/g5/run-1/g5-evidence.json` | `51b268b56b6498be0de9a0d57fe7122023ec60f4082bb13fcbfded825050fd0b` |
| G5 host library（lane build） | `runs/g5-host-build/target/release/libpgagent_wasm.dylib` | `e8b0a3369a21347ded542c8c5da80f98fe694b00466ffd6e3a6894eab368af91` |
| 正例 echo component | `v29/.scratch/g5-executor-wp4/guests/echo.declared.wasm` | `f2b75bac844afd2bf571da53ea8764480e665296efb2f2cd57df714019f093b8` |
| 最小 JS/TS declared component | `runs/build-1/out/ts-quickjs-opt-sync.declared.wasm` | `071b519cd38ca7fd6af0d899101753d709a5a6f612815bb9245ea82a9dc9f3bf`（973,588 bytes） |
| 最小 admission envelope | 同上 | 1,298,753 bytes（1.239× 1 MiB） |

关键计数：2 clean rounds × 6 variants = 12 base + 12 declared components；12/12 超 65,536 bytes；12/12 超 envelope 1 MiB；12/12 `inspect` = `binary_size_limit`；12/12 resolver = `input_too_large`；24/24 SQL `artifact_admit` = `malformed_envelope`；12/12 approval = `malformed_envelope`；12/12 native = `catalog_conflict`；12/12 public `execute_step` = `executor_unwired`；JS/TS 新增 receipt = 0；正例 echo receipt = 1（fuel_consumed=383）；6/6 变体两轮 clean build 不一致；同目录重复 2/2 不一致；Wasmtime 51 语义验证 18/18 通过；Wasmtime 44：StarlingMonkey 2/2 table 实例化失败 + 2/2 放宽 table 后 trap，QuickJS 4/4 变体（async/sync × opt/non-opt）编译或解析失败。

---

**最终 Verdict：NO-GO。** 当前 G5 core ABI、WASI-off、zero-import、component ≤65,536 bytes、memory ≤16 MiB、table ≤1,024、fuel ≤1e9、input/output ≤1 MiB、depth 1 和 Wasmtime 44.0.0 合同下，真实 JS/TS guest 不能被 admission、不能通过 G5 executor 执行，且 jco/componentize 构建不满足两轮 clean build 字节一致要求。最小必要变更为：提高 component/envelope（以及 StarlingMonkey 的 table）上限、解决 Wasmtime 44 兼容性、并建立确定性 componentization；这些均需用户/架构拍板，不在 preflight 中放宽。
