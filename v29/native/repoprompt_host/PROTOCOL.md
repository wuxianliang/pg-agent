# `repoprompt-tool-framed-json@1`

Status: N0 protocol preflight for V29 G10. This document describes what the
artifact in this directory implements and what the N0 harness verifies. It is
**not** a Cordis contract, not an install/pin descriptor, and not a Gate PASS.

## 1. Framing

```
frame    := length(4 bytes, big-endian uint32) ++ payload(length bytes)
payload  := UTF-8 canonical JSON, exactly the declared length, nothing else
stdout   := frames only, no banners, no logs, no trailing bytes
stderr   := bounded (<= 4096 bytes) diagnostic lines `host: <code>\n`
```

* The length prefix is validated **before** the payload is allocated.
  `length > 65536` is rejected from the prefix alone; the host does not read or
  allocate the body, emits one `frame_too_large` error frame and exits `10`.
* `length == 0` → `empty_frame`, exit `10`.
* A payload shorter than the declared length (EOF mid-frame) → `short_frame`,
  exit `10`.
* One generation is strictly serial: at most one frame is in flight.
* `stdout` is written with a single `write(2)` path that refuses to emit any
  frame larger than 262144 bytes; when a legitimate response would exceed it,
  the host substitutes a small `response_too_large` error frame.

### Canonical JSON

A payload is accepted iff re-encoding the parsed value reproduces the received
bytes. Concretely:

* object keys sorted ascending by UTF-8 bytes, duplicate keys rejected;
* no insignificant whitespace, no trailing bytes, no BOM;
* strings: only `\"`, `\\`, `\b`, `\t`, `\n`, `\f`, `\r` and `\u00xx`
  (lowercase hex) for C0 controls; all other scalars as raw UTF-8
  (`ensure_ascii=False`, no `/` escaping);
* numbers: JSON integers only (`-?(0|[1-9][0-9]*)`); floats/exponents rejected;
* UTF-8 must be valid; lone surrogates rejected.

The canonical byte sequence is by construction identical to
`json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))`
for `{object, array, string, integer, bool, null}`. The Python harness
re-encodes every received frame and fails on any difference.

## 2. Handshake (required first)

Request:

```json
{"kind":"handshake","protocol":"repoprompt-tool-framed-json@1","request_id":"hs-1"}
```

Optional `require` object pins identity and is checked *by the host*:

```json
{"require":{"implemented_catalog_digest":"sha256:…","protocol_digest":"sha256:…","artifact_digest":"sha256:…"}}
```

Any mismatch → error frame (`catalog_digest_mismatch` / `protocol_digest_mismatch`
/ `artifact_digest_mismatch`) then exit `13`. Allowed handshake keys:
`protocol`, `kind`, `request_id`, `require`. A second handshake →
`handshake_already_done` (connection stays open).

Response:

```json
{
  "artifact": {
    "artifact_digest": "sha256:<self-hash of argv[0]>",
    "name": "repoprompt-tool-host",
    "platform": "macos-arm64",
    "size_bytes": 227464
  },
  "error_codes": ["…sorted code list…"],
  "framing": {
    "error_frame_request_id": "null_when_unparseable",
    "header_bytes": 4,
    "length_encoding": "big_endian_uint32",
    "payload_encoding": "utf8_canonical_json",
    "stdout": "frames_only"
  },
  "implemented_catalog_digest": "sha256:…",
  "kind": "handshake",
  "limits": {
    "max_content_bytes": 196608,
    "max_file_bytes": 4194304,
    "max_request_bytes": 65536,
    "max_response_bytes": 262144,
    "max_symbols": 200,
    "max_wall_ms": 30000
  },
  "protocol": "repoprompt-tool-framed-json@1",
  "protocol_digest": "sha256:…",
  "request_id": "hs-1",
  "status": "ok",
  "tools": [
    {"descriptor": {…}, "name": "read_file", "schema_digest": "sha256:…"},
    {"descriptor": {…}, "name": "get_code_structure", "schema_digest": "sha256:…"}
  ],
  "usage": {"calls": 0, "wall_ms": 0},
  "v": 1
}
```

`artifact_digest` is the child's **self-report**; it is not evidence. V29 must
hash the artifact itself before spawn and compare (the N0 harness does exactly
that). The child never reports a `generation`, and the host never trusts one:
generation identity belongs to the RuntimeBinding (N1/N2), not to this protocol.

### Digest definitions

```
protocol_digest            = "sha256:" + sha256(canonical({
  "error_codes": sorted(error_codes),
  "framing": framing,
  "id": protocol,
  "limits": limits,
  "version": v
}))

schema_digest(tool)        = "sha256:" + sha256(canonical(tool.descriptor))

implemented_catalog_digest = "sha256:" + sha256(canonical({
  "catalog_version": "1",
  "protocol": protocol,
  "tools": [descriptor…]          # tools listed in ascending name order
}))
```

Every one of these is recomputed independently by the harness from the
handshake fields themselves, then compared against `manifest.json`. A host that
printed a constant without implementing the catalog would fail the recomputation.

## 3. Tool calls

Request (closed schema — any other key is `unexpected_field`):

```json
{
  "arguments": {"path": "Sources/Fixture.swift", "offset": 1, "limit": 5},
  "call_id": "call-1",
  "kind": "request",
  "protocol": "repoprompt-tool-framed-json@1",
  "request_id": "req-1",
  "tool": "read_file"
}
```

* `request_id` / `call_id`: `[A-Za-z0-9._:/-]{1,128}`, opaque, echoed verbatim
  in the response. The host never invents correlation identity.
* Requests before a successful handshake → `handshake_required`.
* Unknown `tool` → `unknown_tool` (the two implemented names only).

Response:

```json
{
  "call_id": "call-1",
  "kind": "response",
  "protocol": "repoprompt-tool-framed-json@1",
  "request_id": "req-1",
  "result": {…},
  "status": "ok",
  "tool": "read_file",
  "usage": {"calls": 1, "wall_ms": 0},
  "v": 1
}
```

Error response (same envelope, no `result`):

```json
{"call_id":"call-1","error":{"code":"path_traversal"},"kind":"response",
 "protocol":"…","request_id":"req-1","status":"error","tool":"read_file",
 "usage":{"calls":1,"wall_ms":0},"v":1}
```

Optional `error.detail` only ever carries a sanitized lowercase token
(`{"field":"extra"}`, `{"tool":"apply_edits"}`, `{"kind":"call"}`) so no
attacker-controlled string can reach the wire through a diagnostic.

### 3.1 `read_file` (slot `slot:tools:repo_read_file`)

Arguments: `path` (required), `offset` (optional, 1-based line, default 1),
`limit` (optional, 1..2000 lines, default 200).

Result fields (closed set, all present):

| field | meaning |
|---|---|
| `path` | the validated relative path as sent |
| `offset` | first returned line (1-based) |
| `limit` | effective line limit |
| `total_lines` | lines in the file (`\n`-terminated lines; a trailing newline does not add a phantom line) |
| `returned_lines` | number of lines in `content` |
| `content` | **exact file bytes** of the returned line range, including line terminators |
| `truncated` | `true` iff a further page exists or a line was cut |
| `line_truncated` | `true` iff `content` ends inside one line |
| `next_offset` | line number to request next, or `null` |
| `bytes_returned` | UTF-8 byte length of `content` |
| `file_sha256` | whole-file digest, so a receipt can bind exact content |

Rules: `content` is a byte-exact slice (never re-joined), so line endings and
non-ASCII bytes survive unchanged. Content is capped at
`max_content_bytes` (196608) by dropping whole lines; if a single line exceeds
the budget it is cut on a UTF-8 scalar boundary, `line_truncated=true`, and
`next_offset` skips the remainder so pagination always advances. Files that are
not valid UTF-8 → `not_utf8_text`. Files above `max_file_bytes` →
`file_too_large`.

### 3.2 `get_code_structure` (slot `slot:tools:repo_get_code_structure`)

Arguments: `path` (required). Closed schema.

Result fields:

| field | meaning |
|---|---|
| `path`, `language`, `line_count`, `file_sha256` | identity |
| `symbols[]` | `{kind,name,line,container,signature,doc}` with `kind` ∈ `struct/class/enum/protocol/actor/extension/function/initializer/property` |
| `symbol_count` | capped at `max_symbols` (200) |
| `comments[]` | `{line,text}` first line per comment, capped at `max_comments` (100) |
| `comment_lines` | total comment lines seen |
| `counts` | `{types,functions,initializers,properties}` |
| `truncated` | `true` iff the symbol cap was hit |
| `scan` | `{kind:"line_oriented_heuristic_v1", max_symbols, max_comments}` |

`signature` is the declaration head up to the opening brace (≤200 chars);
`doc` is the first line of the immediately preceding doc comment (≤120 chars).
The tool never returns the file body: local variable names, statement text and
string literal bodies are absent from the result. The scanner is line-oriented,
not tree-sitter; the limits are declared by `scan.kind` and documented in
`Sources/Codemap.swift`.

## 4. Errors

| code | when |
|---|---|
| `artifact_digest_mismatch`, `catalog_digest_mismatch`, `protocol_digest_mismatch` | handshake `require` rejected (exit 13) |
| `duplicate_key` | duplicate object key |
| `empty_frame` | zero-length frame (exit 10) |
| `file_too_large` | file above `max_file_bytes` |
| `frame_too_large` | request length prefix above `max_request_bytes` (exit 10) |
| `handshake_already_done`, `handshake_required` | handshake state |
| `internal_error` | invariant failure |
| `invalid_arguments`, `invalid_request`, `invalid_identity` | malformed call |
| `invalid_json`, `non_canonical_json`, `invalid_utf8`, `number_not_integer` | payload rejection |
| `not_utf8_text` | file is not valid UTF-8 |
| `offset_out_of_range` | `offset > total_lines` on a non-empty file |
| `path_absolute`, `path_invalid`, `path_not_found`, `path_not_regular`, `path_symlink`, `path_traversal`, `path_unreadable` | path containment |
| `protocol_mismatch`, `unexpected_kind`, `unexpected_field`, `unknown_tool` | request shape |
| `root_not_absolute`, `root_not_directory`, `root_symlink`, `root_unavailable` | startup only (exit 11, no frames) |
| `response_too_large` | encoded response exceeded `max_response_bytes` |
| `short_frame` | EOF mid-frame (exit 10) |

## 5. Path containment

`--root` must be an absolute path to a real directory (a symlink root is
refused). Each request path must be relative, non-empty, ≤4096 bytes, with no
`.`/`..`/empty component, ≤32 components.

Containment is enforced with `openat(2)` + `O_NOFOLLOW`: every intermediate hop
is opened as `O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC`, the final object as
`O_RDONLY|O_NOFOLLOW|O_CLOEXEC`, and `fstat(2)` must report a regular file.
Because the bytes come from the fd that was validated, symlink components can
never be traversed — including symlinks that point *inside* the root. Rename
races change which inode the name denotes but cannot escape the gate.

Residual (explicitly **not** claimed by N0): same-UID writers can still alter
fixture content between calls; cross-UID isolation, sandbox profiles, code
signing, protected staging and FD/env inheritance across a real spawn are N2.

## 6. Process contract

```
argv  = [<absolute artifact path>, "--root", <absolute fixture root>]
env   = allowlist only: LC_ALL, LANG, TZ   (the host reads no environment at all)
cwd   = caller's choice; the host never resolves bare names
exit  = 0 clean EOF | 10 framing | 11 usage/root/self-identity | 12 reserved (internal invariant) | 13 handshake pin
```

No network, no shell, no child processes, no dynamic loading: the binary links
only `libSystem` and the Swift runtime and its undefined-symbol set is the
read-only syscall subset (`open/openat/read/close/fstat/fstatat/lstat/stat/
realpath/clock_gettime/signal/write`) plus Swift runtime symbols.
