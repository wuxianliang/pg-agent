# pgagent:fiber-host@1.1.0#fiber

The single authoritative host-world WIT for the synchronous G7 Host Import slice.
There is no second hand-written host WIT: `v29/wasm/pgagent_wasm/wit/fiber-host.wit`
is explicitly not created.

The bytes are design §6.1 verbatim: `package pgagent:fiber-host@1.1.0`, world
`fiber`, one export `step`, two imports `invoke` and `query`. Line endings are
LF, there is no BOM, and the file is 305 bytes. Core
(`pgagent-fiber-core-1.0.0-fiber`) keeps its original bytes and is not a
superset relationship: `fiber-host` has its own package/version, admission
profile, linker, runtime manifest and public SQL entry.

`expected_wit_source_digest` is SHA-256 of
`v29-wasm-host-admission-profile-v1/expected-wit` NUL plus those raw bytes. The
domain prefix follows the `profile_id` of this contract, matching the core
convention where the domain is
`v29-wasm-admission-profile-v1/expected-wit`.

`expected_surface_digest` is produced only by the pinned, clean-built
`v29-dig-surface-resolver` in `admit-host` mode with the host profile. It is
intentionally `null` with
`expected_surface_digest_status = "pending_clean_resolver_build"` until that
resolver rebuild is reproducible on this host: the surface digest is never
hand-written, and a placeholder digest would silently weaken the four-layer
consistency check. Every consumer must fail closed while it is `null`.

`limits_profile_digest` is SHA-256 of the frozen limits profile
`docs/designs/v29-g0/pgagent-component/limits-v29-wasm-admission-profile-v1.md`,
the same document the core contract pins. Declaration-layer limits (64 imports,
64 exports, 64 capabilities, 4096-byte declaration, 65536-byte component) are
shared; host execution ceilings (depth, child calls, handles, SQL time/rows/
bytes) are not in this file and live in `host_runtime_manifest.json`.

Scope and non-goals:

- This contract covers admission of a host-world component only. It grants no
  execution: Host Import stays closed until the host policy row exists and the
  reentry matrix has passed.
- Approval, attestation and build identity for host artifacts are separate from
  core; a core approval can never authorize a host artifact.
- `query` is a restricted read-only capability registration path; it is not a
  general SQL door and is not part of the Harness `observe` contract.
- Process/provider/external targets are recognised and truncated with
  `external_target_requires_commit`; they are not dispatched by this slice.
