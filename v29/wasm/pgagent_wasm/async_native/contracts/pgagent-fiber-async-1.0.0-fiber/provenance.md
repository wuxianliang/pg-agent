# pgagent:fiber-async@1.0.0#fiber

The single authoritative async-world WIT for the V29 G9-1 admission slice. It is
the real 0E/0P probe WIT, byte for byte, and it is not a hand-written redesign.

## Source and frozen bytes

- E3 handoff bundle: the 2027-01-01 0E/0P qualification bundle, identified by
  its `bundle.json` SHA-256 `5190d5616b69814582d0fba50ffef3397ac1e1ef81ec513fe748aaf95a24d47f`
  (14,550 files; the independent G9-0 qualification report of 2027-01-01).
  The bundle is a build input, not a committed artifact.
- WIT file: `probe.wit` from that bundle, SHA-256
  `2d19b45e9cd2b5c573d8d0875fafec8605b5a0bf6bff1562de2d321493884246`,
  589 bytes, LF only, no BOM. `expected.wit` is those exact bytes.
- Rust A/B reference components from the same bundle: `a.wasm` SHA-256
  `fd8f35c708824389750407641b1618c0143a5d48063cff5448101696676a34f9`
  and `b.wasm` SHA-256 `712b0b67975f47d7618c20cb13910fb6a1f15381cb4a8fac5ca2bf72ff261569`,
  each 58,082 bytes. Both decode to this surface and produce the same
  `expected_surface_digest`.
- The E3 report records the real WIT digest above and the independently decoded
  type-surface digest `eb60dea7…f97`; that digest is the host-side type face and
  is **not** this admission surface digest. `expected_surface_digest` here is
  produced only by the pinned async resolver below.

The file declares `package pgagent:fiber-async@1.0.0`, world `fiber`:

- imports (both `async func`, both host-mediated): `invoke(handle: u64, op: u32,
  payload: list<u8>) -> result<list<u8>, list<u8>>` and `query(handle: u64,
  params: list<u8>) -> result<list<u8>, list<u8>>`.
- exports (all `async func`): `step`, `bounce(value: future<u32>) -> future<u32>`,
  `relay(value: stream<u8>) -> stream<u8>`, `consume-future(value: future<u32>)
  -> u32`, `consume-stream(value: stream<u8>, granularity: u32) -> list<u8>`.

`future<u32>` and `stream<u8>` are real component-model async types, not byte
simulations. Direction is positional and part of the canonical surface: a
future/stream in a parameter is consumed by the callee, one in a result is
produced by the callee. There is **zero `string`** anywhere (including errors),
no `char`, no resource/handle, no error-context, no WASI import, no shared
memory, no thread feature, no guest-visible stack switching and no stackful ABI.

## Profile and digest domains

- `profile_id`: `v29-wasm-async-admission-profile-v1`
- `abi_coordinate` / `contract_id`: `pgagent:fiber-async@1.0.0#fiber`
- declaration schema: `v29-wasm-admission-declaration-v1`
- parser coordinate: `wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0`

| Domain | Use |
|---|---|
| `v29-wasm-async-admission-profile-v1/surface` | canonical surface payload digest |
| `v29-wasm-async-admission-profile-v1/expected-wit` | `sha256(domain \|\| 0x00 \|\| raw WIT bytes)` |
| `v29-wasm-async-admission-profile-v1/section` | per-section records (`capabilities`, `exports`, `imports`, `pgagent_component`) |
| `v29-wasm-async-admission-profile-v1/admission-context` | profile/schema/parser/model context |

Every framed digest is `sha256(domain || 0x00 || payload)`. The context digest
uses the same `u64 length + bytes` / `u32` layout as the core G5 profile; only
the domain and profile values differ. Core/host digests, IDs, approvals and
contexts never transfer to this profile.

## Canonical surface model

The resolver reuses the reviewed v1 surface model and adds the async delta; it
is a new independent crate, not the frozen G5 resolver. Model version is 1 with
magic `V29ASYN` (the frozen core uses `V29SURF`), so equal-numbered
components across profiles can never collide:

- every function carries its kind tag (2 = async freestanding) and the `async`
  bit; `future<T>` and `stream<T>` are first-class type expressions (tag `0x55`
  and `0x56`, optional payload) and first-class named types (tags 14/15);
- type references are renumbered by deterministic traversal, parser-internal
  IDs are excluded, strings are length-prefixed UTF-8 with no normalization,
  and named sets/surfaces are sorted by raw UTF-8 bytes;
- package/version/world binding is part of the payload, so a component without
  an embedded declaration still binds through the frozen expected WIT, and a
  same-shaped component with a different world name cannot reuse the digest;
- the digest is always derived from the canonical payload at run time
  (`sha256(domain || 0x00 || payload)`), never hand-written and never read from
  the artifact's own claims.

The declaration carrier is a canonical JSON custom section `pgagent:component`
(≤4096 bytes) with exactly the keys
`capabilities, component, exports, imports, profile, schema, schema_version`;
`imports=["invoke","query"]`, `exports=["bounce","consume-future",
"consume-stream","relay","step"]` and `capabilities=["invoke","query"]` are
closed sets. Components and declared components are capped at 65,536 bytes;
the two 58,082-byte E3 references plus a declaration stay below that cap.

## Resolver identity and layered rejection

- Crate: `v29/wasm/pgagent_wasm/async_resolver` (standalone `[workspace]`,
  package `v29-async-dig-surface-resolver`, binary of the same name). The
  canonical-JSON and declaration support code is inlined into its single
  `src/main.rs`, so the crate has no source dependency on the frozen G5
  `resolver/` tree. `Cargo.lock` keeps the reviewed dependency set
  (`anyhow 1.0.103`, `serde_json 1.0.140`, `sha2 0.10.9`, `wasmparser 0.264.0`,
  `wit-parser 0.264.0`) and `rust-toolchain.toml` pins Rust 1.99.1.
- Build: `async_resolver/build.py` copies the crate to a fresh directory outside
  the repository, points a private `CARGO_HOME` at the read-only E3 vendor and
  runs `cargo +1.99.1 build --release --locked --offline`. Two clean builds on
  this host produce the identical binary; the digest, size, source tree, lock,
  vendor inventory and toolchain are recorded in
  `async_expected_contract_manifest.json#resolver`. That manifest — not this
  file and not the caller — is the registration source for the resolver digest.
- Rejection is layered so a capability failure is never confused with a type or
  world error:
  1. carrier/declaration: canonical JSON, closed keys/arrays, exact identity,
     `≤4096` bytes, one declaration section;
  2. structure validation: component model on, component-model async on,
     stackful ABI **off**, stack switching **off**, threads/shared memory off,
     fixed-length lists/maps extras off; stackful or stack-switching use is
     reported as such;
  3. async surface: exact import/export allowlist and order, both imports and
     all five exports must be freestanding `async func`, no interface
     imports/exports, no `wasi:` names, no qualified external names, and a full
     type walk that rejects `string`, resources/handles and error-context;
  4. expected contract: the actual component surface payload must equal the
     surface built independently from this frozen WIT (package/version/world,
     directions, async bits and exact types), otherwise
     `expected_contract_mismatch`;
  5. capability qualification: `future.forward`/`stream.forward` are not
     qualified by 0E/0P. They are not treated as supported just because a parser
     or engine build can decode them; a component that needs them is rejected
     with `async_builtin_not_qualified`, after the type/world checks, so the
     original negative fixtures keep their distinct causes instead of collapsing
     into one validation error.

  `bytes`-simulated async, a synchronous world, a core/host world, an extra
  import, a WASI import, a string type, a stackful component and an unqualified
  async builtin therefore fail for different, observable reasons.

## Trusted entry and scope

`v29/wasm/pgagent_wasm/async_admission.py` exposes the trusted entry used by the
gate and the SQL-side registration: it verifies this WIT, `contract.json` and
the manifest digests on every call, resolves the resolver **read-only** from a
fixed private build cache, verifies the binary SHA-256 and `version`
coordinates before running `admit-async`, and then derives the 12-key canonical
envelope. A missing or mismatched cached binary is a typed `resolver_binary_missing`
refusal; it never builds, downloads or selects a caller-supplied path. Building
is an explicit, separate pre-build step (`async_resolver/build.py`, see the
repository README) run before the gate. A caller can pass component bytes only;
it cannot pass a resolver path, a surface digest or a resolver digest, and a
modified expected WIT/contract/manifest fails closed.

Scope and non-goals:

- This contract covers **admission only**. It grants no execution: the G9-1
  extension is the existing 1.1.0 build, no executor/entry is installed, and a
  request to execute fails closed until G9-2 delivers the separate execution
  set. Approval/attestation and policy are separate admission-side facts, not an
  execution permit, and this profile adds no V25/Cordis business ledger.
- It does not enable production, does not define L2/L3 scheduling or
  continuation, and does not claim G9 or G9-S1 PASS.
- The frozen core/host contracts, resolver, runtime manifests, control file,
  SQL and historical evidence keep their original bytes.

## Trust boundary of the first-version static pin

The manifest's `qualified_artifacts` block is a self-contained declaration source:
four declared artifacts (E3 Rust A/B, C17, MoonBit), their raw and declared
digests and sizes, the canonical declaration identity and digest, the two-round
index digests, the E3 manifest/lock/vendor/source-tree digests, the engine
fingerprint and the independent resolver binding. It carries no private evidence
paths, and admission never reads historical preflight raw evidence.
`resolve_async` always parses a component first; `build_async_envelope` then
rejects any artifact whose declared digest is not one of the four.

This pin is a source fact, not an approval (SQL approval/attestation remains a
separate admission-side fact), and it is not a general supply-chain guarantee:
an attacker who can rewrite the whole checkout (manifest, code, contract and
resolver) as the same UID is outside what local file checks can prevent.
Independent review and the external audit of the private qualification evidence
remain the authority for the declared values; consumers must reject an untrusted
replacement instead of re-deriving trust at runtime.

Bare component decoding cannot prove the provenance of a same-shaped world: a
differently named world with identical types decodes indistinguishably from
this one. Provenance therefore rests on the trusted build source, the canonical
declaration identity and resolution against this frozen `expected.wit`, not on
the decoded type face alone.
