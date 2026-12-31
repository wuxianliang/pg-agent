# v29/native/repoprompt_host — macOS host-owned read-only Swift tool host (N0)

Status: **N0 artifact + protocol preflight.** Real Swift executable, real framed
stdio protocol, synthetic read-only fixture. Not a Cordis plugin, not connected
to PG, no model calls, no network. See
[`docs/plans/v29-native-tool-plane-2026-12-29.md`](../../../docs/plans/v29-native-tool-plane-2026-12-29.md)
§9.2–§9.3 for the slice and the stop conditions.

Verified by `v29/tests/test_native_service_protocol.py`:

```bash
uv run --frozen python v29/tests/test_native_service_protocol.py
```

## What is here

| path | role |
|---|---|
| `Sources/*.swift` | the whole host (2,137 lines across 8 files, `import Darwin` only) |
| `build.sh` | reproducible offline build, fixed absolute tools, `env -i`, fixed flags |
| `PROTOCOL.md` | `repoprompt-tool-framed-json@1`: framing, canonical JSON, handshake, both tool schemas, errors, exit codes |
| `manifest.json` | artifact identity (path/sha256/size), protocol + implemented catalog digests, tool→slot map, launch argv/env, build reproducibility record |
| `NOTICE` | provenance: no vendored code, no external source compiled |
| `testsupport/escape_decoy.txt` | file *outside* the fixture root for escape negatives |
| `build/` | build output (git-ignored); `build/build-report.json` records the exact argv |

The fixture workspace is `v29/tests/fixtures/g10_workspace/Sources/Fixture.swift`
(synthetic, read-only, names deliberately unrelated to the file name).

## Build

```bash
./build.sh                                   # -> build/repoprompt-tool-host
/usr/bin/shasum -a 256 build/repoprompt-tool-host
```

Two clean builds on the reference toolchain produce the same digest (recorded in
`manifest.json` → `build.clean_build_digests`). After any `Sources/` change,
rebuild and re-pin with:

```bash
uv run --frozen python v29/tests/test_native_service_protocol.py --emit-manifest > manifest.json
``` The build uses
`/usr/bin/env -i PATH=/usr/bin:/bin LC_ALL=C TZ=UTC ZERO_AR_DATE=1
/usr/bin/swiftc -O -swift-version 5 -module-name RepoPromptToolHost …`; no tool is
resolved through the caller's `PATH` and no environment variable is inherited.

## Run

```bash
printf '' | ./build/repoprompt-tool-host --root "$PWD/../../tests/fixtures/g10_workspace"
# exit 0
```

The host speaks frames on stdin/stdout; see `PROTOCOL.md`. `stderr` carries only
`host: <code>` lines, bounded to 4096 bytes.

## Implemented tools

| tool | slot | side effect | result |
|---|---|---|---|
| `read_file` | `slot:tools:repo_read_file` | none | byte-exact 1-based line page, explicit `truncated`/`line_truncated`/`next_offset`, `file_sha256` |
| `get_code_structure` | `slot:tools:repo_get_code_structure` | none | types/members/functions/comment lines with bounded signatures; never the file body |

`apply_edits`, `workspace_context`, search, git and everything else from the
spike are **not** implemented. The spike's line-JSON transport is **not** used.

## Identity values for N1/N2/N3

Take them from `manifest.json` and confirm against the live handshake:

* `artifact.sha256` + `artifact.size_bytes`
* `protocol_digest`
* `implemented_catalog_digest`
* per-tool `schema_digest`
* launch: `argv = [<abs artifact>, "--root", <abs root>]`, `env = {LC_ALL, LANG, TZ}` only

## What N0 does **not** prove (→ N2)

* code signing / notarisation / protected immutable staging;
* sandbox or cross-UID isolation, seatbelt profiles;
* FD and environment inheritance across a *supervised* spawn (the child is
  launched directly by the harness here);
* preemptive per-call deadlines (the host declares `max_wall_ms=30000` and its
  work is bounded by construction; it does not preempt);
* runtime network-deny proof beyond the static/binary symbol evidence;
* crash, kill, late-reply, ACK-loss and dispose/drain behaviour (N2);
* Cordis install/pin/RuntimeBinding/settlement (N1/N3).

Also honest: this is a **real Swift artifact** but a **minimal host**, not
RepoPrompt's Swift implementation. Reusing `RepoPromptCodeMapCore` /
`MCPDomainCanonicalWorkspaceService` needs an authorised, digest-pinned external
source coordinate (see `NOTICE`) and remains open work.
