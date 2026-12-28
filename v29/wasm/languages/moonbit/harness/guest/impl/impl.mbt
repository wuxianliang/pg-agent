// V29 G6-3 MoonBit formal envelope-v1 guest for
// `pgagent:fiber-core@1.0.0#fiber`.
//
// Isolated harness module (`pgagent/g6_harness`) that leaves the H5c raw
// preflight guest (`v29/wasm/languages/moonbit/guest/**`) byte-identical.  The
// generated canonical ABI package (`gen/cabi`) and `impl/bindings.mbt` are
// exact copies of the H5c/H5b patched templates, so the allocator fix
// (`size + 8`, `init_array8(ptr, size)`) and the `cabi_post_step` post-return
// export stay in force.
//
// `step(input : Array[Byte]) -> Result[Array[Byte], String]` receives the
// COMPLETE canonical `v29-harness-envelope-v1` request CBOR (contract §4.1 /
// §4.2) and returns the COMPLETE canonical response CBOR (§4.3), matching the
// formal C17/Rust guests' `g6-dispatch-u53-v1` test semantics (§4.6):
//
//   * `kind` must be `dispatch` with `call.op == "invoke"`;
//   * `call.input` must be exactly 8 bytes, big-endian N, N <= Uint53;
//   * success output is the canonical S1 business JSON
//     `{"output":{"value":N},"status":"ok","usage":null}` carried in
//     `{v:1, output:<bstr>, disposition:"ok"}` with `usage` omitted;
//   * `call.op != "invoke"` (or a known non-dispatch `kind`) is
//     `refused` / `unsupported_operation`;
//   * a wrong `call.input` length or N > Uint53 is
//     `error` / `invalid_input` with a frozen public detail;
//   * every other malformed / non-canonical / out-of-contract request is
//     `error` / `invalid_input` with a bounded public detail string.
//
// Guest faults are returned as a *successful* canonical ABI `result` whose
// payload is the canonical CBOR error response; the ABI `err` arm is reserved
// for an unreachable encoder inconsistency, exactly like C17/Rust.
//
// The parser is strict and never "best effort": definite lengths only,
// shortest-form heads, text map keys in canonical encoded-key order, no
// duplicate/unknown keys, closed request schema, strict UTF-8, no negative
// integers / floats / tags / null / arrays, no trailing bytes, and G5 budget
// ceilings.  Energy is bounded by the 1 MiB document ceiling.

// ---------------------------------------------------------------------------
// Frozen limits (contract §4.1 / §4.4)
// ---------------------------------------------------------------------------

///| L2 document ceiling: 1 MiB.
const DOC_LIMIT : Int = 1048576

///| Frozen Uint53 ceiling for `call.input` and association integers.
const UINT53_MAX : UInt64 = 9007199254740991

///| G5 budget ceilings for the six `call.budget` entries.
const FUEL_MAX : UInt64 = 1000000000

///|
const INPUT_BYTES_MAX : UInt64 = 1048576

///|
const MEMORY_BYTES_MAX : UInt64 = 16777216

///|
const OUTPUT_BYTES_MAX : UInt64 = 1048576

///|
const TABLE_MAX : UInt64 = 1024

///| `state.bytes` ceiling: 64 KiB.
const STATE_BYTES_MAX : Int = 65536

///| Parser resource ceilings (contract §4.1); the closed schema never reaches
///| these, they exist so the reader fails closed instead of looping.
const MAX_DEPTH : Int = 32

///|
const MAX_NODES : Int = 65536

///| Frozen ABI version carried in `harness.abi_version`.
const ABI_VERSION : String = "pgagent:fiber-core@1.0.0#fiber"

// ---------------------------------------------------------------------------
// Guest fault taxonomy (closed, public-safe detail strings, C17 equivalent)
// ---------------------------------------------------------------------------

///| One guest fault class.  Every class maps to disposition `error` with the
///| closed guest code `invalid_input`; only the bounded detail differs.
enum Detail {
  Empty
  DocTooLarge
  Malformed
  NonCanonical
  Trailing
  NotMap
  BadMapSize
  NotText
  NotBytes
  BadUtf8
  UnknownKey
  MissingField
  BadType
  BadV
  BadKind
  BadAbi
  BadUuid
  BadAttempt
  BadFence
  BadGeneration
  BadPair
  BadKey
  BadOp
  BadDepth
  BadFuel
  BadInputBytes
  BadMemoryBytes
  BadOutputBytes
  BadTable
  BadStateBytes
  BadStateRevision
  BadExpect
  DocOverBudget
  BadInputLen
  InputOverUint53
  Internal
}

///| Bounded public detail for a fault class.  No host/authority error codes,
///| no paths, no credentials, no heap addresses.
fn detail_text(d : Detail) -> String {
  match d {
    Empty => "request document must not be empty"
    DocTooLarge => "request document exceeds the 1 MiB document limit"
    Malformed => "malformed CBOR item"
    NonCanonical => "non-canonical CBOR encoding"
    Trailing => "trailing bytes after request document"
    NotMap => "request must be a definite-length CBOR map"
    BadMapSize => "CBOR map has too many entries"
    NotText => "field must be a CBOR text value"
    NotBytes => "field must be a CBOR byte string value"
    BadUtf8 => "text value is not valid UTF-8"
    UnknownKey => "unexpected, duplicate, or out-of-order map key"
    MissingField => "request is missing a required field"
    BadType => "field has the wrong CBOR type"
    BadV => "v must be exactly 1"
    BadKind => "kind must be dispatch"
    BadAbi => "harness.abi_version is not pgagent:fiber-core@1.0.0#fiber"
    BadUuid => "identifier is not a lowercase canonical UUID"
    BadAttempt => "assoc.attempt is not a positive Uint53"
    BadFence => "assoc.fence must not exceed assoc.attempt"
    BadGeneration => "assoc.generation is not a Uint53"
    BadPair => "assoc.run_id and assoc.generation must appear together"
    BadKey => "call.key must be 1..256 UTF-8 bytes without control characters or surrounding whitespace"
    BadOp => "call.op must be 1..128 UTF-8 bytes"
    BadDepth => "budget.depth must be exactly 1"
    BadFuel => "budget.fuel is outside the frozen ceiling"
    BadInputBytes => "budget.input_bytes is outside the frozen ceiling"
    BadMemoryBytes => "budget.memory_bytes is outside the frozen ceiling"
    BadOutputBytes => "budget.output_bytes is outside the frozen ceiling"
    BadTable => "budget.table_elements is outside the frozen ceiling"
    BadStateBytes => "state.bytes is outside the frozen state limit"
    BadStateRevision => "state.revision is not a Uint53"
    BadExpect => "expect.output_schema_version must be exactly 1"
    DocOverBudget => "request document exceeds budget.input_bytes"
    BadInputLen => "call.input must be exactly 8 bytes"
    InputOverUint53 => "call.input exceeds Uint53"
    Internal => "guest could not process the request"
  }
}

// ---------------------------------------------------------------------------
// Strict canonical CBOR reader
// ---------------------------------------------------------------------------

///| Cursor over the request document.
struct Reader {
  buf : Array[Byte]
  len : Int
  mut pos : Int
  mut nodes : Int
  mut depth : Int
}

///| Parse context filled while walking the closed request schema.
struct Ctx {
  mut op_off : Int
  mut op_len : Int
  mut in_off : Int
  mut in_len : Int
  mut input_bytes : UInt64
  mut attempt : UInt64
  mut fence : UInt64
  mut has_run : Bool
  mut has_generation : Bool
  mut kind_off : Int
  mut kind_len : Int
}

///| Read `width` big-endian bytes as an unsigned integer.
fn take_uint(r : Reader, width : Int) -> Result[UInt64, Detail] {
  if r.len - r.pos < width {
    return Err(Malformed)
  }
  let mut value : UInt64 = 0
  for i in 0..<width {
    value = (value << 8) | r.buf[r.pos + i].to_uint64()
  }
  r.pos = r.pos + width
  Ok(value)
}

///| Read one item head.  Rejects indefinite lengths, reserved additional
///| information, and non-shortest arguments.
fn head(r : Reader) -> Result[(Int, UInt64), Detail] {
  if r.pos >= r.len {
    return Err(Malformed)
  }
  let first = r.buf[r.pos].to_int()
  r.pos = r.pos + 1
  let major = first >> 5
  let info = first & 31
  let mut arg : UInt64 = 0
  if info < 24 {
    arg = info.to_uint64()
  } else if info == 24 {
    let v = match take_uint(r, 1) {
      Ok(x) => x
      Err(e) => return Err(e)
    }
    if v < 24 {
      return Err(NonCanonical)
    }
    arg = v
  } else if info == 25 {
    let v = match take_uint(r, 2) {
      Ok(x) => x
      Err(e) => return Err(e)
    }
    if v < 256 {
      return Err(NonCanonical)
    }
    arg = v
  } else if info == 26 {
    let v = match take_uint(r, 4) {
      Ok(x) => x
      Err(e) => return Err(e)
    }
    if v < 65536 {
      return Err(NonCanonical)
    }
    arg = v
  } else if info == 27 {
    let v = match take_uint(r, 8) {
      Ok(x) => x
      Err(e) => return Err(e)
    }
    if v < 4294967296 {
      return Err(NonCanonical)
    }
    arg = v
  } else {
    return Err(Malformed)
  }
  r.nodes = r.nodes + 1
  if r.nodes > MAX_NODES {
    return Err(Malformed)
  }
  Ok((major, arg))
}

///| Definite-length UTF-8 text span.
fn text_span(r : Reader) -> Result[(Int, Int), Detail] {
  let h = match head(r) {
    Ok(v) => v
    Err(e) => return Err(e)
  }
  let (major, arg) = h
  if major != 3 {
    return Err(NotText)
  }
  if arg > (r.len - r.pos).to_uint64() {
    return Err(Malformed)
  }
  let off = r.pos
  r.pos = r.pos + arg.to_int()
  Ok((off, arg.to_int()))
}

///| Definite-length byte-string span.
fn bytes_span(r : Reader) -> Result[(Int, Int), Detail] {
  let h = match head(r) {
    Ok(v) => v
    Err(e) => return Err(e)
  }
  let (major, arg) = h
  if major != 2 {
    return Err(NotBytes)
  }
  if arg > (r.len - r.pos).to_uint64() {
    return Err(Malformed)
  }
  let off = r.pos
  r.pos = r.pos + arg.to_int()
  Ok((off, arg.to_int()))
}

///| Unsigned integer field with an inclusive range check.
fn uint_field(
  r : Reader,
  min : UInt64,
  max : UInt64,
  detail : Detail,
) -> Result[UInt64, Detail] {
  let h = match head(r) {
    Ok(v) => v
    Err(e) => return Err(e)
  }
  let (major, arg) = h
  if major != 0 {
    return Err(BadType)
  }
  if arg < min || arg > max {
    return Err(detail)
  }
  Ok(arg)
}

///| Definite-length map head with an upper entry bound (the lower bound is
///| enforced by the required-field scan, exactly like the C17 guest).
fn map_head(r : Reader, max : Int) -> Result[Int, Detail] {
  let h = match head(r) {
    Ok(v) => v
    Err(e) => return Err(e)
  }
  let (major, arg) = h
  if major != 5 {
    return Err(NotMap)
  }
  if arg > max.to_uint64() {
    return Err(BadMapSize)
  }
  r.depth = r.depth + 1
  if r.depth > MAX_DEPTH {
    return Err(Malformed)
  }
  Ok(arg.to_int())
}

// ---------------------------------------------------------------------------
// Strict UTF-8 / UUID / call.key predicates
// ---------------------------------------------------------------------------

///| Strict UTF-8 (RFC 3629): no overlongs, no surrogates, max U+10FFFF.
fn utf8_ok(buf : Array[Byte], off : Int, n : Int) -> Bool {
  let mut i = 0
  while i < n {
    let c = buf[off + i].to_int()
    if c < 0x80 {
      i = i + 1
      continue
    }
    let mut need = 0
    let mut lo = 0x80
    let mut hi = 0xbf
    if c >= 0xc2 && c <= 0xdf {
      need = 1
    } else if c == 0xe0 {
      need = 2
      lo = 0xa0
    } else if c >= 0xe1 && c <= 0xec {
      need = 2
    } else if c == 0xed {
      need = 2
      hi = 0x9f
    } else if c >= 0xee && c <= 0xef {
      need = 2
    } else if c == 0xf0 {
      need = 3
      lo = 0x90
    } else if c >= 0xf1 && c <= 0xf3 {
      need = 3
    } else if c == 0xf4 {
      need = 3
      hi = 0x8f
    } else {
      return false
    }
    if i + need >= n {
      return false
    }
    let c1 = buf[off + i + 1].to_int()
    if c1 < lo || c1 > hi {
      return false
    }
    let mut k = 2
    while k <= need {
      let ck = buf[off + i + k].to_int()
      if ck < 0x80 || ck > 0xbf {
        return false
      }
      k = k + 1
    }
    i = i + need + 1
  }
  true
}

///| Lowercase hex digit.
fn hex_lower(c : Int) -> Bool {
  (c >= 48 && c <= 57) || (c >= 97 && c <= 102)
}

///| Canonical dash position, or -1.
fn dash_at(index : Int) -> Int {
  if index == 0 {
    8
  } else if index == 1 {
    13
  } else if index == 2 {
    18
  } else if index == 3 {
    23
  } else {
    -1
  }
}

///| Lowercase canonical UUID: 8-4-4-4-12.  `nonzero` additionally requires at
///| least one non-zero nibble (`assoc.effect_id`).
fn uuid_ok(buf : Array[Byte], off : Int, n : Int, nonzero : Bool) -> Bool {
  if n != 36 {
    return false
  }
  let mut dashes = 0
  let mut i = 0
  while i < n {
    let c = buf[off + i].to_int()
    if dashes < 4 && i == dash_at(dashes) {
      if c != 45 {
        return false
      }
      dashes = dashes + 1
    } else if !hex_lower(c) {
      return false
    }
    i = i + 1
  }
  if dashes != 4 {
    return false
  }
  if nonzero {
    let mut all_zero = true
    let mut j = 0
    while j < n {
      let c = buf[off + j].to_int()
      if c != 45 && c != 48 {
        all_zero = false
        break
      }
      j = j + 1
    }
    if all_zero {
      return false
    }
  }
  true
}

///| ASCII whitespace used for `call.key` trimming.
fn ascii_space(c : Int) -> Bool {
  c == 32 || c == 9 || c == 10 || c == 13
}

///| `call.key`: 1..256 UTF-8 bytes, no control characters (Cc incl. C1), and
///| no surrounding ASCII whitespace.
fn key_ok(buf : Array[Byte], off : Int, n : Int) -> Bool {
  if n < 1 || n > 256 {
    return false
  }
  let mut i = 0
  while i < n {
    let c = buf[off + i].to_int()
    if c < 0x20 || c == 0x7f {
      return false
    }
    if c == 0xc2 && i + 1 < n {
      let next = buf[off + i + 1].to_int()
      if next >= 0x80 && next <= 0x9f {
        return false
      }
    }
    i = i + 1
  }
  if ascii_space(buf[off].to_int()) || ascii_space(buf[off + n - 1].to_int()) {
    return false
  }
  true
}

///| Compare a request text span with an ASCII literal without decoding.
fn text_eq(buf : Array[Byte], off : Int, n : Int, expected : String) -> Bool {
  let encoded = @utf8.encode(expected)
  if encoded.length() != n {
    return false
  }
  let mut i = 0
  while i < n {
    if buf[off + i] != encoded[i] {
      return false
    }
    i = i + 1
  }
  true
}

// ---------------------------------------------------------------------------
// Closed request schema
// ---------------------------------------------------------------------------

///| The seven closed maps of the request document.
const SPEC_TOP : Int = 0

///|
const SPEC_HARNESS : Int = 1

///|
const SPEC_ASSOC : Int = 2

///|
const SPEC_CALL : Int = 3

///|
const SPEC_BUDGET : Int = 4

///|
const SPEC_STATE : Int = 5

///|
const SPEC_EXPECT : Int = 6

///| Field tag space (canonical position within its map).
const F_V : Int = 1

///|
const F_KIND : Int = 2

///|
const F_HARNESS : Int = 3

///|
const F_ASSOC : Int = 4

///|
const F_CALL : Int = 5

///|
const F_STATE : Int = 6

///|
const F_EXPECT : Int = 7

///|
const F_BUILD_ID : Int = 8

///|
const F_ABI : Int = 9

///|
const F_ARTIFACT_ID : Int = 10

///|
const F_FENCE : Int = 11

///|
const F_RUN_ID : Int = 12

///|
const F_ATTEMPT : Int = 13

///|
const F_FIBER_ID : Int = 14

///|
const F_EFFECT_ID : Int = 15

///|
const F_EPISODE_ID : Int = 16

///|
const F_GENERATION : Int = 17

///|
const F_HARNESS_ATTEMPT_ID : Int = 18

///|
const F_OP : Int = 19

///|
const F_KEY : Int = 20

///|
const F_INPUT : Int = 21

///|
const F_BUDGET : Int = 22

///|
const F_FUEL : Int = 23

///|
const F_DEPTH : Int = 24

///|
const F_INPUT_BYTES : Int = 25

///|
const F_MEMORY_BYTES : Int = 26

///|
const F_OUTPUT_BYTES : Int = 27

///|
const F_TABLE_ELEMENTS : Int = 28

///|
const F_STATE_BYTES : Int = 29

///|
const F_STATE_REVISION : Int = 30

///|
const F_OUTPUT_SCHEMA_VERSION : Int = 31

///| Field count of a closed map.
fn spec_count(spec : Int) -> Int {
  if spec == SPEC_TOP {
    7
  } else if spec == SPEC_HARNESS {
    3
  } else if spec == SPEC_ASSOC {
    8
  } else if spec == SPEC_CALL {
    4
  } else if spec == SPEC_BUDGET {
    6
  } else if spec == SPEC_STATE {
    2
  } else {
    1
  }
}

///| `(tag, required)` for position `i` of a closed map.  Positions follow the
///| canonical encoded-key order, so a single forward cursor rejects
///| duplicates, unknown keys, out-of-order keys, and missing required fields.
fn spec_entry(spec : Int, i : Int) -> (Int, Bool) {
  if spec == SPEC_TOP {
    if i == 0 {
      (F_V, true)
    } else if i == 1 {
      (F_CALL, true)
    } else if i == 2 {
      (F_KIND, true)
    } else if i == 3 {
      (F_ASSOC, true)
    } else if i == 4 {
      (F_STATE, false)
    } else if i == 5 {
      (F_EXPECT, true)
    } else {
      (F_HARNESS, true)
    }
  } else if spec == SPEC_HARNESS {
    if i == 0 {
      (F_BUILD_ID, true)
    } else if i == 1 {
      (F_ABI, true)
    } else {
      (F_ARTIFACT_ID, true)
    }
  } else if spec == SPEC_ASSOC {
    if i == 0 {
      (F_FENCE, true)
    } else if i == 1 {
      (F_RUN_ID, false)
    } else if i == 2 {
      (F_ATTEMPT, true)
    } else if i == 3 {
      (F_FIBER_ID, true)
    } else if i == 4 {
      (F_EFFECT_ID, true)
    } else if i == 5 {
      (F_EPISODE_ID, true)
    } else if i == 6 {
      (F_GENERATION, false)
    } else {
      (F_HARNESS_ATTEMPT_ID, true)
    }
  } else if spec == SPEC_CALL {
    if i == 0 {
      (F_OP, true)
    } else if i == 1 {
      (F_KEY, true)
    } else if i == 2 {
      (F_INPUT, true)
    } else {
      (F_BUDGET, true)
    }
  } else if spec == SPEC_BUDGET {
    if i == 0 {
      (F_FUEL, true)
    } else if i == 1 {
      (F_DEPTH, true)
    } else if i == 2 {
      (F_INPUT_BYTES, true)
    } else if i == 3 {
      (F_MEMORY_BYTES, true)
    } else if i == 4 {
      (F_OUTPUT_BYTES, true)
    } else {
      (F_TABLE_ELEMENTS, true)
    }
  } else if spec == SPEC_STATE {
    if i == 0 {
      (F_STATE_BYTES, true)
    } else {
      (F_STATE_REVISION, true)
    }
  } else if i == 0 {
    (F_OUTPUT_SCHEMA_VERSION, true)
  } else {
    (F_OUTPUT_SCHEMA_VERSION, true)
  }
}

///| Canonical text key of a field tag.
fn tag_name(tag : Int) -> String {
  if tag == F_V {
    "v"
  } else if tag == F_KIND {
    "kind"
  } else if tag == F_HARNESS {
    "harness"
  } else if tag == F_ASSOC {
    "assoc"
  } else if tag == F_CALL {
    "call"
  } else if tag == F_STATE {
    "state"
  } else if tag == F_EXPECT {
    "expect"
  } else if tag == F_BUILD_ID {
    "build_id"
  } else if tag == F_ABI {
    "abi_version"
  } else if tag == F_ARTIFACT_ID {
    "logical_artifact_id"
  } else if tag == F_FENCE {
    "fence"
  } else if tag == F_RUN_ID {
    "run_id"
  } else if tag == F_ATTEMPT {
    "attempt"
  } else if tag == F_FIBER_ID {
    "fiber_id"
  } else if tag == F_EFFECT_ID {
    "effect_id"
  } else if tag == F_EPISODE_ID {
    "episode_id"
  } else if tag == F_GENERATION {
    "generation"
  } else if tag == F_HARNESS_ATTEMPT_ID {
    "harness_attempt_id"
  } else if tag == F_OP {
    "op"
  } else if tag == F_KEY {
    "key"
  } else if tag == F_INPUT {
    "input"
  } else if tag == F_BUDGET {
    "budget"
  } else if tag == F_FUEL {
    "fuel"
  } else if tag == F_DEPTH {
    "depth"
  } else if tag == F_INPUT_BYTES {
    "input_bytes"
  } else if tag == F_MEMORY_BYTES {
    "memory_bytes"
  } else if tag == F_OUTPUT_BYTES {
    "output_bytes"
  } else if tag == F_TABLE_ELEMENTS {
    "table_elements"
  } else if tag == F_STATE_BYTES {
    "bytes"
  } else if tag == F_STATE_REVISION {
    "revision"
  } else {
    "output_schema_version"
  }
}

///| UTF-8 text field that must equal an ASCII literal.
fn text_field_eq(
  r : Reader,
  expected : String,
  detail : Detail,
) -> Result[Unit, Detail] {
  let span = match text_span(r) {
    Ok(v) => v
    Err(e) => return Err(e)
  }
  let (off, len) = span
  if !utf8_ok(r.buf, off, len) {
    return Err(BadUtf8)
  }
  if !text_eq(r.buf, off, len, expected) {
    return Err(detail)
  }
  Ok(())
}

///| UUID text field.
fn uuid_field(r : Reader, nonzero : Bool) -> Result[Unit, Detail] {
  let span = match text_span(r) {
    Ok(v) => v
    Err(e) => return Err(e)
  }
  let (off, len) = span
  if !utf8_ok(r.buf, off, len) {
    return Err(BadUtf8)
  }
  if !uuid_ok(r.buf, off, len, nonzero) {
    return Err(BadUuid)
  }
  Ok(())
}

///| Parse one field value into the parse context.
fn field_value(r : Reader, tag : Int, ctx : Ctx) -> Result[Unit, Detail] {
  if tag == F_V {
    let _ = match uint_field(r, 1, 1, BadV) {
      Ok(v) => v
      Err(e) => return Err(e)
    }
    return Ok(())
  }
  if tag == F_KIND {
    let span = match text_span(r) {
      Ok(v) => v
      Err(e) => return Err(e)
    }
    let (off, len) = span
    if !utf8_ok(r.buf, off, len) {
      return Err(BadUtf8)
    }
    ctx.kind_off = off
    ctx.kind_len = len
    return Ok(())
  }
  if tag == F_HARNESS {
    return parse_map(r, SPEC_HARNESS, ctx)
  }
  if tag == F_ASSOC {
    return parse_map(r, SPEC_ASSOC, ctx)
  }
  if tag == F_CALL {
    return parse_map(r, SPEC_CALL, ctx)
  }
  if tag == F_STATE {
    return parse_map(r, SPEC_STATE, ctx)
  }
  if tag == F_EXPECT {
    return parse_map(r, SPEC_EXPECT, ctx)
  }
  if tag == F_BUILD_ID {
    return uuid_field(r, false)
  }
  if tag == F_ABI {
    return text_field_eq(r, ABI_VERSION, BadAbi)
  }
  if tag == F_ARTIFACT_ID {
    return uuid_field(r, false)
  }
  if tag == F_FENCE {
    let v = match uint_field(r, 0, UINT53_MAX, BadFence) {
      Ok(x) => x
      Err(e) => return Err(e)
    }
    ctx.fence = v
    return Ok(())
  }
  if tag == F_RUN_ID {
    ctx.has_run = true
    return uuid_field(r, false)
  }
  if tag == F_ATTEMPT {
    let v = match uint_field(r, 1, UINT53_MAX, BadAttempt) {
      Ok(x) => x
      Err(e) => return Err(e)
    }
    ctx.attempt = v
    return Ok(())
  }
  if tag == F_FIBER_ID {
    return uuid_field(r, false)
  }
  if tag == F_EFFECT_ID {
    return uuid_field(r, true)
  }
  if tag == F_EPISODE_ID {
    return uuid_field(r, false)
  }
  if tag == F_GENERATION {
    ctx.has_generation = true
    let _ = match uint_field(r, 0, UINT53_MAX, BadGeneration) {
      Ok(v) => v
      Err(e) => return Err(e)
    }
    return Ok(())
  }
  if tag == F_HARNESS_ATTEMPT_ID {
    return uuid_field(r, false)
  }
  if tag == F_OP {
    let span = match text_span(r) {
      Ok(v) => v
      Err(e) => return Err(e)
    }
    let (off, len) = span
    if !utf8_ok(r.buf, off, len) {
      return Err(BadUtf8)
    }
    if len < 1 || len > 128 {
      return Err(BadOp)
    }
    ctx.op_off = off
    ctx.op_len = len
    return Ok(())
  }
  if tag == F_KEY {
    let span = match text_span(r) {
      Ok(v) => v
      Err(e) => return Err(e)
    }
    let (off, len) = span
    if !utf8_ok(r.buf, off, len) {
      return Err(BadUtf8)
    }
    if !key_ok(r.buf, off, len) {
      return Err(BadKey)
    }
    return Ok(())
  }
  if tag == F_INPUT {
    let span = match bytes_span(r) {
      Ok(v) => v
      Err(e) => return Err(e)
    }
    let (off, len) = span
    if len > DOC_LIMIT {
      return Err(DocTooLarge)
    }
    ctx.in_off = off
    ctx.in_len = len
    return Ok(())
  }
  if tag == F_BUDGET {
    return parse_map(r, SPEC_BUDGET, ctx)
  }
  if tag == F_FUEL {
    let _ = match uint_field(r, 1, FUEL_MAX, BadFuel) {
      Ok(v) => v
      Err(e) => return Err(e)
    }
    return Ok(())
  }
  if tag == F_DEPTH {
    let _ = match uint_field(r, 1, 1, BadDepth) {
      Ok(v) => v
      Err(e) => return Err(e)
    }
    return Ok(())
  }
  if tag == F_INPUT_BYTES {
    let v = match uint_field(r, 1, INPUT_BYTES_MAX, BadInputBytes) {
      Ok(x) => x
      Err(e) => return Err(e)
    }
    ctx.input_bytes = v
    return Ok(())
  }
  if tag == F_MEMORY_BYTES {
    let _ = match uint_field(r, 1, MEMORY_BYTES_MAX, BadMemoryBytes) {
      Ok(v) => v
      Err(e) => return Err(e)
    }
    return Ok(())
  }
  if tag == F_OUTPUT_BYTES {
    let _ = match uint_field(r, 1, OUTPUT_BYTES_MAX, BadOutputBytes) {
      Ok(v) => v
      Err(e) => return Err(e)
    }
    return Ok(())
  }
  if tag == F_TABLE_ELEMENTS {
    let _ = match uint_field(r, 0, TABLE_MAX, BadTable) {
      Ok(v) => v
      Err(e) => return Err(e)
    }
    return Ok(())
  }
  if tag == F_STATE_BYTES {
    let span = match bytes_span(r) {
      Ok(v) => v
      Err(e) => return Err(e)
    }
    let (_, len) = span
    if len > STATE_BYTES_MAX {
      return Err(BadStateBytes)
    }
    return Ok(())
  }
  if tag == F_STATE_REVISION {
    let _ = match uint_field(r, 0, UINT53_MAX, BadStateRevision) {
      Ok(v) => v
      Err(e) => return Err(e)
    }
    return Ok(())
  }
  if tag == F_OUTPUT_SCHEMA_VERSION {
    let _ = match uint_field(r, 1, 1, BadExpect) {
      Ok(v) => v
      Err(e) => return Err(e)
    }
    return Ok(())
  }
  Err(Internal)
}

///| Strictly ordered map walker for one closed schema layer.
fn parse_map(r : Reader, spec : Int, ctx : Ctx) -> Result[Unit, Detail] {
  let nfields = spec_count(spec)
  let count = match map_head(r, nfields) {
    Ok(v) => v
    Err(e) => return Err(e)
  }
  let mut i = 0
  let mut k = 0
  while k < count {
    let span = match text_span(r) {
      Ok(v) => v
      Err(e) => return Err(e)
    }
    let (koff, klen) = span
    if !utf8_ok(r.buf, koff, klen) {
      return Err(BadUtf8)
    }
    let mut found = false
    while !found {
      if i >= nfields {
        return Err(UnknownKey)
      }
      let entry = spec_entry(spec, i)
      let (tag, required) = entry
      if text_eq(r.buf, koff, klen, tag_name(tag)) {
        found = true
      } else if required {
        return Err(UnknownKey)
      } else {
        i = i + 1
      }
    }
    let entry = spec_entry(spec, i)
    let (tag, _) = entry
    let parsed = field_value(r, tag, ctx)
    match parsed {
      Ok(_) => ()
      Err(e) => return Err(e)
    }
    i = i + 1
    k = k + 1
  }
  while i < nfields {
    let entry = spec_entry(spec, i)
    let (_, required) = entry
    if required {
      return Err(MissingField)
    }
    i = i + 1
  }
  r.depth = r.depth - 1
  Ok(())
}

// ---------------------------------------------------------------------------
// Request document
// ---------------------------------------------------------------------------

///| Outcome of a structurally valid envelope.
enum Parsed {
  Invoke(UInt64)
  Unknown
  Trap
  Denied
  Refused
}

///| Parse the complete `v29-harness-envelope-v1` request document.
fn parse_envelope(input : Array[Byte]) -> Result[Parsed, Detail] {
  let n = input.length()
  if n == 0 {
    return Err(Empty)
  }
  if n > DOC_LIMIT {
    return Err(DocTooLarge)
  }
  let r : Reader = { buf: input, len: n, pos: 0, nodes: 0, depth: 0 }
  let ctx : Ctx = {
    op_off: 0,
    op_len: 0,
    in_off: 0,
    in_len: 0,
    input_bytes: 0,
    attempt: 0,
    fence: 0,
    has_run: false,
    has_generation: false,
    kind_off: 0,
    kind_len: 0,
  }
  let top = parse_map(r, SPEC_TOP, ctx)
  match top {
    Ok(_) => ()
    Err(e) => return Err(e)
  }
  if r.pos != r.len {
    return Err(Trailing)
  }
  if ctx.kind_len == 0 {
    return Err(BadKind)
  }
  let is_dispatch = text_eq(input, ctx.kind_off, ctx.kind_len, "dispatch")
  let mut known_kind = is_dispatch
  if !known_kind {
    known_kind = text_eq(input, ctx.kind_off, ctx.kind_len, "inverse")
  }
  if !known_kind {
    known_kind = text_eq(input, ctx.kind_off, ctx.kind_len, "teardown")
  }
  if !known_kind {
    known_kind = text_eq(input, ctx.kind_off, ctx.kind_len, "observe")
  }
  if !known_kind {
    return Err(BadKind)
  }
  if ctx.has_run != ctx.has_generation {
    return Err(BadPair)
  }
  if ctx.fence > ctx.attempt {
    return Err(BadFence)
  }
  if n.to_uint64() > ctx.input_bytes {
    return Err(DocOverBudget)
  }
  if !is_dispatch {
    return Ok(Refused)
  }
  let is_invoke = ctx.op_len == 6 && text_eq(input, ctx.op_off, ctx.op_len, "invoke")
  let is_unknown = ctx.op_len == 10 && text_eq(input, ctx.op_off, ctx.op_len, "g6.unknown")
  let is_trap = ctx.op_len == 7 && text_eq(input, ctx.op_off, ctx.op_len, "g6.trap")
  let is_denied = ctx.op_len == 9 && text_eq(input, ctx.op_off, ctx.op_len, "g6.denied")
  if !(is_invoke || is_unknown || is_trap || is_denied) {
    return Ok(Refused)
  }
  if ctx.in_len != 8 {
    return Err(BadInputLen)
  }
  let mut value : UInt64 = 0
  for i in 0..<8 {
    value = (value << 8) | input[ctx.in_off + i].to_uint64()
  }
  if value > UINT53_MAX {
    return Err(InputOverUint53)
  }
  if is_unknown {
    return Ok(Unknown)
  }
  if is_trap {
    return Ok(Trap)
  }
  if is_denied {
    return Ok(Denied)
  }
  Ok(Invoke(value))
}

// ---------------------------------------------------------------------------
// Canonical CBOR writer (encoded-key order)
// ---------------------------------------------------------------------------

///| Push one byte.
fn push_byte(out : Array[Byte], v : Int) -> Unit {
  out.push(v.to_byte())
}

///| Push a definite-length text head.
fn push_text_head(out : Array[Byte], n : Int) -> Unit {
  if n < 24 {
    push_byte(out, 0x60 + n)
  } else if n < 256 {
    push_byte(out, 0x78)
    push_byte(out, n)
  } else {
    push_byte(out, 0x79)
    push_byte(out, (n >> 8) & 0xff)
    push_byte(out, n & 0xff)
  }
}

///| Push a definite-length byte-string head.
fn push_bytes_head(out : Array[Byte], n : Int) -> Unit {
  if n < 24 {
    push_byte(out, 0x40 + n)
  } else if n < 256 {
    push_byte(out, 0x58)
    push_byte(out, n)
  } else {
    push_byte(out, 0x59)
    push_byte(out, (n >> 8) & 0xff)
    push_byte(out, n & 0xff)
  }
}

///| Push the raw UTF-8 bytes of a literal (no head).
fn push_raw(out : Array[Byte], s : String) -> Unit {
  let encoded = @utf8.encode(s)
  let n = encoded.length()
  for i in 0..<n {
    out.push(encoded[i])
  }
}

///| Push a complete CBOR text item.
fn push_text(out : Array[Byte], s : String) -> Unit {
  let encoded = @utf8.encode(s)
  push_text_head(out, encoded.length())
  let n = encoded.length()
  for i in 0..<n {
    out.push(encoded[i])
  }
}

///| Business output `{"output":{"value":N},"status":"ok","usage":null}`.
fn build_business(n : UInt64) -> Array[Byte] {
  let out : Array[Byte] = Array::new(capacity=64)
  push_raw(out, "{\"output\":{\"value\":")
  let digits : Array[Byte] = Array::new(capacity=20)
  if n == 0 {
    digits.push(b'0')
  } else {
    let mut rest = n
    while rest > 0 {
      let digit = (rest % 10).to_int()
      digits.push((48 + digit).to_byte())
      rest = rest / 10
    }
  }
  let mut i = digits.length() - 1
  while i >= 0 {
    out.push(digits[i])
    i = i - 1
  }
  push_raw(out, "},\"status\":\"ok\",\"usage\":null}")
  out
}

///| `{v:1, output:<bstr>, disposition:"ok"}` (usage omitted).
fn encode_ok(n : UInt64) -> Array[Byte] {
  let business = build_business(n)
  let out : Array[Byte] = Array::new(capacity=96)
  push_byte(out, 0xa3)
  push_text(out, "v")
  push_byte(out, 0x01)
  push_text(out, "output")
  push_bytes_head(out, business.length())
  let n_business = business.length()
  for i in 0..<n_business {
    out.push(business[i])
  }
  push_text(out, "disposition")
  push_text(out, "ok")
  out
}

///| `{v:1, error:{code,detail}, disposition:error|refused}`.
fn encode_error(code : String, detail : String, refused : Bool) -> Array[Byte] {
  let out : Array[Byte] = Array::new(capacity=160)
  push_byte(out, 0xa3)
  push_text(out, "v")
  push_byte(out, 0x01)
  push_text(out, "error")
  push_byte(out, 0xa2)
  push_text(out, "code")
  push_text(out, code)
  push_text(out, "detail")
  push_text(out, detail)
  push_text(out, "disposition")
  if refused {
    push_text(out, "refused")
  } else {
    push_text(out, "error")
  }
  out
}

///| `{v:1, error:{code:"outcome_unknown",detail:...}, disposition:"unknown"}`.
fn encode_unknown() -> Array[Byte] {
  let out : Array[Byte] = Array::new(capacity=160)
  push_byte(out, 0xa3)
  push_text(out, "v")
  push_byte(out, 0x01)
  push_text(out, "error")
  push_byte(out, 0xa2)
  push_text(out, "code")
  push_text(out, "outcome_unknown")
  push_text(out, "detail")
  push_text(out, "guest step outcome could not be determined")
  push_text(out, "disposition")
  push_text(out, "unknown")
  out
}

// ---------------------------------------------------------------------------
// Frozen guest entry points
// ---------------------------------------------------------------------------

///| Frozen G6 envelope-v1 entry point: complete canonical request CBOR in,
///| complete canonical response CBOR out.  Guest faults are ABI `ok` results
///| carrying the canonical error response, matching C17/Rust.
pub fn step(input : Array[Byte]) -> Result[Array[Byte], String] {
  let parsed = parse_envelope(input)
  match parsed {
    Ok(Invoke(n)) => Ok(encode_ok(n))
    Ok(Unknown) => Ok(encode_unknown())
    Ok(Trap) => abort("g6 trap probe")
    Ok(Denied) => Err("guest step denied")
    Ok(Refused) =>
      Ok(
        encode_error(
          "unsupported_operation",
          "operation is not supported by the G6 baseline guest",
          true,
        ),
      )
    Err(d) => Ok(encode_error("invalid_input", detail_text(d), false))
  }
}

///| Canonical ABI post-return: release every ABI buffer allocated for this
///| call.  `wasm-tools component new` wires this as
///| `(post-return $cabi_post_step)` on the lifted `step` function.
#export_name("cabi_post_step")
pub fn cabi_post_step(retptr : Int) -> Unit {
  ignore(retptr)
  @cabi.cabi_reset()
}
