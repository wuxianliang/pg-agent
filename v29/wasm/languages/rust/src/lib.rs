//! V29 G6-2 formal Rust guest for `pgagent:fiber-core@1.0.0#fiber`.
//!
//! Zero-import, dependency-free, `#![no_std]` implementation of the frozen
//! `v29-harness-envelope-v1` guest contract
//! (`docs/designs/v29-g6-guest-contract-2026-12-28.md` §4, §4.6).
//!
//! `step(input: list<u8>) -> result<list<u8>, string>` receives the complete
//! canonical CBOR request document (never a bare business payload) and always
//! answers with a successful canonical-ABI `ok` result carrying a canonical
//! CBOR `v29-harness-envelope-v1` response:
//!
//! * accepted `call.op == "invoke"` with `call.input` exactly 8 bytes
//!   big-endian and `N <= Uint53`:
//!   `{v: 1, output: bstr, disposition: "ok"}` where `output` is the canonical
//!   S1 business JSON `{"output":{"value":N},"status":"ok","usage":null}`
//!   (compact UTF-8, no trailing LF). `usage` is omitted.
//! * any other `call.op`:
//!   `{v: 1, error: {code: "unsupported_operation", detail: ...},
//!   disposition: "refused"}`
//! * wrong `call.input` length: guest `error` / `invalid_input` with detail
//!   `call.input must be exactly 8 bytes`
//! * `N > Uint53`: guest `error` / `invalid_input` with detail
//!   `call.input exceeds Uint53`
//! * malformed / non-canonical / out-of-contract request: guest `error` /
//!   `invalid_input` with a bounded public detail string.
//!
//! The parser is deliberately strict (`v29-cbor-profile-v1`): definite-length
//! maps/text/bstr/uint only, shortest-form heads, canonical map key order
//! (encoded text-key length then lexicographic), no duplicate or unknown keys,
//! no trailing bytes, strict UTF-8 text, no negative integers/floats/tags/
//! null/arrays, and explicit document/budget ceilings. There is no
//! "best-effort" decoding path and no fallback that trusts the caller.
//!
//! Build: `build.sh` (pinned toolchain, offline, two clean rounds) ->
//! `cargo build --release --locked --offline --target wasm32-unknown-unknown`
//! -> `wasm-tools component embed/new` -> `pgagent:component` declaration
//! custom section -> `wasm-tools validate` / `component targets`.
//!
//! Memory: a static bump heap behind `cabi_realloc` capped at
//! `HEAP_CAP` (2 MiB + 4 KiB, far below the 16 MiB G5 linear-memory ceiling).
//! The input slice is parsed completely before the bump pointer is reclaimed;
//! no reference into the caller's input buffer survives the parse. The
//! canonical ABI result tuple is the static `RESULT` area:
//! `+0` discriminant (`0` = ok), `+4` payload pointer, `+8` payload length.

#![no_std]

use core::panic::PanicInfo;

/// `v29-harness-envelope-v1` request/response document ceiling (1 MiB).
const DOC_LIMIT: u64 = 1_048_576;
/// `state.bytes` ceiling from the frozen vector limits (64 KiB).
const STATE_LIMIT: u64 = 65_536;
/// Largest exactly representable integer `N` accepted by the frozen semantics.
const UINT53_MAX: u64 = 9_007_199_254_740_991;
/// The ABI version the request must declare in `harness.abi_version`.
const ABI_VERSION: &[u8] = b"pgagent:fiber-core@1.0.0#fiber";
/// G5 ceilings for the six `call.budget` entries.
const FUEL_CEILING: u64 = 1_000_000_000;
const INPUT_BYTES_CEILING: u64 = 1_048_576;
const MEMORY_BYTES_CEILING: u64 = 16_777_216;
const OUTPUT_BYTES_CEILING: u64 = 1_048_576;
const TABLE_ELEMENTS_CEILING: u64 = 1_024;
/// Only depth 1 is a valid G6 budget (contract §4.4).
const DEPTH_REQUIRED: u64 = 1;
/// Parser resource ceilings (contract §4.1).
const MAX_DEPTH: u32 = 32;
const MAX_NODES: u32 = 65_536;
/// Bounded text sizes; every contract value is far below these.
const MAX_TEXT_KEY: u64 = 64;
const MAX_TEXT_VALUE: u64 = 256;
const MAX_ID: u64 = 128;

/// Enough for the 1 MiB request plus response/build slack, and far below the
/// G5 16 MiB memory ceiling.
const HEAP_CAP: usize = 2 * 1024 * 1024 + 4096;
static mut HEAP: [u8; HEAP_CAP] = [0; HEAP_CAP];
static mut HEAP_USED: usize = 0;
static mut RESULT: [u32; 3] = [0; 3];

/// Stack buffer for the encoded response; the largest possible response is
/// well under 128 bytes (success with a 16-digit N, or an ~100 byte error).
const RESPONSE_CAP: usize = 160;
const BUSINESS_CAP: usize = 96;

#[panic_handler]
fn panic(_info: &PanicInfo<'_>) -> ! {
    core::arch::wasm32::unreachable()
}

// ---------------------------------------------------------------------------
// Errors
// ---------------------------------------------------------------------------

/// Guest-layer faults. Every one maps to `disposition="error"` with the closed
/// guest code `invalid_input`; only the bounded public detail differs.
#[derive(Clone, Copy)]
enum Fault {
    /// Not definite-length canonical CBOR, or a non-canonical encoding.
    Codec,
    /// Structurally canonical but not the frozen request schema.
    Schema,
    /// Document larger than the 1 MiB request ceiling.
    Document,
    /// `call.budget` outside the G5 ceilings.
    Budget,
    /// `call.input` is not exactly 8 bytes.
    InputLen,
    /// `call.input` decodes above Uint53.
    InputRange,
}

impl Fault {
    fn detail(self) -> &'static [u8] {
        match self {
            Fault::Codec => b"request is not canonical CBOR",
            Fault::Schema => b"request does not match the v29-harness-envelope-v1 contract",
            Fault::Document => b"request exceeds the 1 MiB document limit",
            Fault::Budget => b"request exceeds the G6 budget ceilings",
            Fault::InputLen => b"call.input must be exactly 8 bytes",
            Fault::InputRange => b"call.input exceeds Uint53",
        }
    }
}

/// Result of decoding one request document.
#[derive(Clone, Copy)]
enum Parsed {
    /// Accepted dispatch with a Uint53 value.
    Invoke(u64),
    /// G6 revision 2 deterministic test probe: envelope `unknown` response.
    Unknown,
    /// G6 revision 2 deterministic test probe: canonical ABI trap.
    Trap,
    /// G6 revision 2 deterministic test probe: canonical ABI `err`.
    Denied,
    /// A known but unimplemented operation (non-dispatch `kind` or unsupported
    /// `call.op`) is refused by the guest.
    Refused,
    /// The request is rejected with a guest error.
    Fault(Fault),
}

// ---------------------------------------------------------------------------
// Canonical CBOR reader
// ---------------------------------------------------------------------------

struct Reader<'a> {
    buf: &'a [u8],
    pos: usize,
    nodes: u32,
    depth: u32,
}

impl<'a> Reader<'a> {
    fn new(buf: &'a [u8]) -> Reader<'a> {
        Reader {
            buf,
            pos: 0,
            nodes: 0,
            depth: 0,
        }
    }

    fn take_byte(&mut self) -> Result<u8, Fault> {
        if self.pos >= self.buf.len() {
            return Err(Fault::Codec);
        }
        let byte = self.buf[self.pos];
        self.pos += 1;
        Ok(byte)
    }

    fn take_bytes(&mut self, len: u64) -> Result<&'a [u8], Fault> {
        if len > (self.buf.len() - self.pos) as u64 {
            return Err(Fault::Codec);
        }
        let start = self.pos;
        self.pos += len as usize;
        Ok(&self.buf[start..self.pos])
    }

    fn take_uint_exact(&mut self, width: usize) -> Result<u64, Fault> {
        let bytes = self.take_bytes(width as u64)?;
        let mut value: u64 = 0;
        let mut index = 0;
        while index < width {
            value = (value << 8) | bytes[index] as u64;
            index += 1;
        }
        Ok(value)
    }

    /// Read one data head, enforcing definite lengths and shortest-form
    /// (preferred) serialization. `28..=31` (reserved / indefinite) is
    /// rejected.
    fn head(&mut self) -> Result<(u8, u64), Fault> {
        let first = self.take_byte()?;
        let major = first >> 5;
        let info = first & 0x1f;
        let value: u64 = match info {
            0..=23 => info as u64,
            24 => {
                let value = self.take_byte()? as u64;
                if value < 24 {
                    return Err(Fault::Codec);
                }
                value
            }
            25 => {
                let value = self.take_uint_exact(2)?;
                if value < 256 {
                    return Err(Fault::Codec);
                }
                value
            }
            26 => {
                let value = self.take_uint_exact(4)?;
                if value < 65_536 {
                    return Err(Fault::Codec);
                }
                value
            }
            27 => {
                let value = self.take_uint_exact(8)?;
                if value < 4_294_967_296 {
                    return Err(Fault::Codec);
                }
                value
            }
            _ => return Err(Fault::Codec),
        };
        self.nodes += 1;
        if self.nodes > MAX_NODES {
            return Err(Fault::Codec);
        }
        Ok((major, value))
    }

    /// Unsigned integer only, shortest form (enforced by `head`).
    fn uint(&mut self) -> Result<u64, Fault> {
        let (major, value) = self.head()?;
        if major != 0 {
            return Err(Fault::Codec);
        }
        Ok(value)
    }

    /// Definite-length UTF-8 text, bounded to `max` bytes.
    fn text(&mut self, max: u64) -> Result<&'a [u8], Fault> {
        let (major, len) = self.head()?;
        if major != 3 {
            return Err(Fault::Codec);
        }
        if len > max {
            return Err(Fault::Schema);
        }
        let bytes = self.take_bytes(len)?;
        if core::str::from_utf8(bytes).is_err() {
            return Err(Fault::Codec);
        }
        Ok(bytes)
    }

    /// Definite-length byte string, bounded to `max` bytes. `overflow` selects
    /// the fault reported when the bound is exceeded.
    fn bstr(&mut self, max: u64, overflow: Fault) -> Result<&'a [u8], Fault> {
        let (major, len) = self.head()?;
        if major != 2 {
            return Err(Fault::Codec);
        }
        if len > max {
            return Err(overflow);
        }
        self.take_bytes(len)
    }

    /// Definite-length map whose entry count must be in `min..=max`.
    fn map(&mut self, min: u64, max: u64) -> Result<u64, Fault> {
        let (major, len) = self.head()?;
        if major != 5 {
            return Err(Fault::Codec);
        }
        if len < min || len > max {
            return Err(Fault::Schema);
        }
        self.depth += 1;
        if self.depth > MAX_DEPTH {
            return Err(Fault::Codec);
        }
        Ok(len)
    }

    fn leave_map(&mut self) {
        self.depth -= 1;
    }
}

/// Enforce canonical map key order: strictly increasing by
/// (encoded text-key length, lexicographic bytes). Adjacent duplicates are
/// therefore rejected as non-canonical.
fn key_after(prev: Option<(usize, &[u8])>, key: &[u8]) -> Result<(), Fault> {
    if let Some((prev_len, prev_key)) = prev {
        let ordered = key.len() > prev_len || (key.len() == prev_len && key > prev_key);
        if !ordered {
            return Err(Fault::Codec);
        }
    }
    Ok(())
}

fn non_empty_id(reader: &mut Reader<'_>) -> Result<(), Fault> {
    let value = reader.text(MAX_ID)?;
    if value.is_empty() {
        return Err(Fault::Schema);
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Request schema
// ---------------------------------------------------------------------------

struct Call<'a> {
    op: &'a [u8],
    input: &'a [u8],
}

fn parse_harness(reader: &mut Reader<'_>) -> Result<(), Fault> {
    let count = reader.map(3, 3)?;
    let mut prev: Option<(usize, &[u8])> = None;
    let mut seen: u8 = 0;
    let mut index = 0;
    while index < count {
        let key = reader.text(MAX_TEXT_KEY)?;
        key_after(prev, key)?;
        prev = Some((key.len(), key));
        if key == b"build_id" {
            non_empty_id(reader)?;
            seen |= 1;
        } else if key == b"abi_version" {
            let abi = reader.text(MAX_TEXT_VALUE)?;
            if abi != ABI_VERSION {
                return Err(Fault::Schema);
            }
            seen |= 2;
        } else if key == b"logical_artifact_id" {
            non_empty_id(reader)?;
            seen |= 4;
        } else {
            return Err(Fault::Schema);
        }
        index += 1;
    }
    reader.leave_map();
    if seen != 7 {
        return Err(Fault::Schema);
    }
    Ok(())
}

fn parse_assoc(reader: &mut Reader<'_>) -> Result<(), Fault> {
    let count = reader.map(6, 8)?;
    let mut prev: Option<(usize, &[u8])> = None;
    let mut seen: u8 = 0;
    let mut run_id = false;
    let mut generation = false;
    let mut index = 0;
    while index < count {
        let key = reader.text(MAX_TEXT_KEY)?;
        key_after(prev, key)?;
        prev = Some((key.len(), key));
        if key == b"fence" {
            let _ = reader.uint()?;
            seen |= 1;
        } else if key == b"run_id" {
            non_empty_id(reader)?;
            run_id = true;
        } else if key == b"attempt" {
            let _ = reader.uint()?;
            seen |= 2;
        } else if key == b"fiber_id" {
            non_empty_id(reader)?;
            seen |= 4;
        } else if key == b"effect_id" {
            non_empty_id(reader)?;
            seen |= 8;
        } else if key == b"generation" {
            let _ = reader.uint()?;
            generation = true;
        } else if key == b"episode_id" {
            non_empty_id(reader)?;
            seen |= 16;
        } else if key == b"harness_attempt_id" {
            non_empty_id(reader)?;
            seen |= 32;
        } else {
            return Err(Fault::Schema);
        }
        index += 1;
    }
    reader.leave_map();
    if seen != 63 {
        return Err(Fault::Schema);
    }
    // `run_id` / `generation` are a paired, conditionally present association.
    if run_id != generation {
        return Err(Fault::Schema);
    }
    Ok(())
}

fn parse_budget(reader: &mut Reader<'_>) -> Result<(), Fault> {
    let count = reader.map(6, 6)?;
    let mut prev: Option<(usize, &[u8])> = None;
    let mut seen: u8 = 0;
    let mut index = 0;
    while index < count {
        let key = reader.text(MAX_TEXT_KEY)?;
        key_after(prev, key)?;
        prev = Some((key.len(), key));
        if key == b"fuel" {
            if reader.uint()? > FUEL_CEILING {
                return Err(Fault::Budget);
            }
            seen |= 1;
        } else if key == b"depth" {
            if reader.uint()? != DEPTH_REQUIRED {
                return Err(Fault::Budget);
            }
            seen |= 2;
        } else if key == b"input_bytes" {
            if reader.uint()? > INPUT_BYTES_CEILING {
                return Err(Fault::Budget);
            }
            seen |= 4;
        } else if key == b"memory_bytes" {
            if reader.uint()? > MEMORY_BYTES_CEILING {
                return Err(Fault::Budget);
            }
            seen |= 8;
        } else if key == b"output_bytes" {
            if reader.uint()? > OUTPUT_BYTES_CEILING {
                return Err(Fault::Budget);
            }
            seen |= 16;
        } else if key == b"table_elements" {
            if reader.uint()? > TABLE_ELEMENTS_CEILING {
                return Err(Fault::Budget);
            }
            seen |= 32;
        } else {
            return Err(Fault::Schema);
        }
        index += 1;
    }
    reader.leave_map();
    if seen != 63 {
        return Err(Fault::Schema);
    }
    Ok(())
}

fn parse_call<'a>(reader: &mut Reader<'a>) -> Result<Call<'a>, Fault> {
    let count = reader.map(4, 4)?;
    let mut prev: Option<(usize, &'a [u8])> = None;
    let mut op: Option<&'a [u8]> = None;
    let mut key_seen = false;
    let mut input: Option<&'a [u8]> = None;
    let mut budget_seen = false;
    let mut index = 0;
    while index < count {
        let key = reader.text(MAX_TEXT_KEY)?;
        key_after(prev, key)?;
        prev = Some((key.len(), key));
        if key == b"op" {
            let value = reader.text(MAX_TEXT_VALUE)?;
            if value.is_empty() {
                return Err(Fault::Schema);
            }
            op = Some(value);
        } else if key == b"key" {
            let value = reader.text(MAX_TEXT_VALUE)?;
            if value.is_empty() {
                return Err(Fault::Schema);
            }
            key_seen = true;
        } else if key == b"input" {
            input = Some(reader.bstr(DOC_LIMIT, Fault::Document)?);
        } else if key == b"budget" {
            parse_budget(reader)?;
            budget_seen = true;
        } else {
            return Err(Fault::Schema);
        }
        index += 1;
    }
    reader.leave_map();
    match (op, input) {
        (Some(op), Some(input)) if key_seen && budget_seen => Ok(Call { op, input }),
        _ => Err(Fault::Schema),
    }
}

fn parse_expect(reader: &mut Reader<'_>) -> Result<(), Fault> {
    let count = reader.map(1, 1)?;
    let key = reader.text(MAX_TEXT_KEY)?;
    if key != b"output_schema_version" {
        return Err(Fault::Schema);
    }
    let value = reader.uint()?;
    reader.leave_map();
    let _ = count;
    if value != 1 {
        return Err(Fault::Schema);
    }
    Ok(())
}

fn parse_state(reader: &mut Reader<'_>) -> Result<(), Fault> {
    let count = reader.map(2, 2)?;
    let mut prev: Option<(usize, &[u8])> = None;
    let mut bytes_seen = false;
    let mut revision_seen = false;
    let mut index = 0;
    while index < count {
        let key = reader.text(MAX_TEXT_KEY)?;
        key_after(prev, key)?;
        prev = Some((key.len(), key));
        if key == b"bytes" {
            let _ = reader.bstr(STATE_LIMIT, Fault::Schema)?;
            bytes_seen = true;
        } else if key == b"revision" {
            let _ = reader.uint()?;
            revision_seen = true;
        } else {
            return Err(Fault::Schema);
        }
        index += 1;
    }
    reader.leave_map();
    if !bytes_seen || !revision_seen {
        return Err(Fault::Schema);
    }
    Ok(())
}

/// The frozen closed set of envelope kinds (contract §4.2).
fn known_kind(kind: &[u8]) -> bool {
    kind == b"dispatch" || kind == b"inverse" || kind == b"teardown" || kind == b"observe"
}

fn parse_envelope(input: &[u8]) -> Result<Parsed, Fault> {
    if input.is_empty() {
        return Err(Fault::Codec);
    }
    if input.len() as u64 > DOC_LIMIT {
        return Err(Fault::Document);
    }
    let mut reader = Reader::new(input);
    let count = reader.map(6, 7)?;
    let mut prev: Option<(usize, &[u8])> = None;
    let mut seen: u8 = 0;
    let mut kind: Option<&[u8]> = None;
    let mut call: Option<Call<'_>> = None;
    let mut index = 0;
    while index < count {
        let key = reader.text(MAX_TEXT_KEY)?;
        key_after(prev, key)?;
        prev = Some((key.len(), key));
        if key == b"v" {
            if reader.uint()? != 1 {
                return Err(Fault::Schema);
            }
            seen |= 1;
        } else if key == b"kind" {
            let value = reader.text(MAX_TEXT_VALUE)?;
            if value.is_empty() {
                return Err(Fault::Schema);
            }
            kind = Some(value);
        } else if key == b"harness" {
            parse_harness(&mut reader)?;
            seen |= 2;
        } else if key == b"assoc" {
            parse_assoc(&mut reader)?;
            seen |= 4;
        } else if key == b"call" {
            call = Some(parse_call(&mut reader)?);
        } else if key == b"state" {
            parse_state(&mut reader)?;
        } else if key == b"expect" {
            parse_expect(&mut reader)?;
            seen |= 8;
        } else {
            return Err(Fault::Schema);
        }
        index += 1;
    }
    reader.leave_map();
    // No trailing bytes are allowed after the top-level document.
    if reader.pos != reader.buf.len() {
        return Err(Fault::Codec);
    }
    if seen != 15 {
        return Err(Fault::Schema);
    }
    let kind = match kind {
        Some(kind) => kind,
        None => return Err(Fault::Schema),
    };
    let call = match call {
        Some(call) => call,
        None => return Err(Fault::Schema),
    };
    if !known_kind(kind) {
        return Err(Fault::Schema);
    }
    // G6 baseline + revision 2 deterministic test probe operations.  These
    // probe ops are test-semantics only; full request validation still runs
    // before any trap/err/unknown observation.
    if kind != b"dispatch" {
        return Ok(Parsed::Refused);
    }
    let known_op = call.op == b"invoke"
        || call.op == b"g6.unknown"
        || call.op == b"g6.trap"
        || call.op == b"g6.denied";
    if !known_op {
        return Ok(Parsed::Refused);
    }
    if call.input.len() != 8 {
        return Err(Fault::InputLen);
    }
    let mut value: u64 = 0;
    let mut index = 0;
    while index < 8 {
        value = (value << 8) | call.input[index] as u64;
        index += 1;
    }
    if value > UINT53_MAX {
        return Err(Fault::InputRange);
    }
    match call.op {
        b"invoke" => Ok(Parsed::Invoke(value)),
        b"g6.unknown" => Ok(Parsed::Unknown),
        b"g6.trap" => Ok(Parsed::Trap),
        b"g6.denied" => Ok(Parsed::Denied),
        _ => unreachable!(),
    }
}

fn parse_request(input: &[u8]) -> Parsed {
    match parse_envelope(input) {
        Ok(parsed) => parsed,
        Err(fault) => Parsed::Fault(fault),
    }
}

// ---------------------------------------------------------------------------
// Canonical CBOR writer
// ---------------------------------------------------------------------------

struct Writer<'a> {
    buf: &'a mut [u8],
    len: usize,
}

impl<'a> Writer<'a> {
    fn new(buf: &'a mut [u8]) -> Writer<'a> {
        Writer { buf, len: 0 }
    }

    fn byte(&mut self, value: u8) {
        // Direct indexing is intentional: an overflow is a programming error
        // and traps through the panic handler instead of truncating a response.
        self.buf[self.len] = value;
        self.len += 1;
    }

    fn bytes(&mut self, data: &[u8]) {
        let mut index = 0;
        while index < data.len() {
            self.byte(data[index]);
            index += 1;
        }
    }

    fn head(&mut self, major: u8, value: u64) {
        let base = major << 5;
        if value < 24 {
            self.byte(base | value as u8);
        } else if value < 256 {
            self.byte(base | 24);
            self.byte(value as u8);
        } else if value < 65_536 {
            self.byte(base | 25);
            self.byte((value >> 8) as u8);
            self.byte(value as u8);
        } else if value < 4_294_967_296 {
            self.byte(base | 26);
            self.byte((value >> 24) as u8);
            self.byte((value >> 16) as u8);
            self.byte((value >> 8) as u8);
            self.byte(value as u8);
        } else {
            self.byte(base | 27);
            self.byte((value >> 56) as u8);
            self.byte((value >> 48) as u8);
            self.byte((value >> 40) as u8);
            self.byte((value >> 32) as u8);
            self.byte((value >> 24) as u8);
            self.byte((value >> 16) as u8);
            self.byte((value >> 8) as u8);
            self.byte(value as u8);
        }
    }

    fn uint(&mut self, value: u64) {
        self.head(0, value);
    }

    fn text(&mut self, value: &[u8]) {
        self.head(3, value.len() as u64);
        self.bytes(value);
    }

    fn bstr(&mut self, value: &[u8]) {
        self.head(2, value.len() as u64);
        self.bytes(value);
    }
}

// ---------------------------------------------------------------------------
// Business output
// ---------------------------------------------------------------------------

/// Canonical S1 business JSON `{"output":{"value":N},"status":"ok","usage":null}`
/// (UTF-8, compact, keys sorted, no trailing LF, decimal N without sign or
/// leading zeros). Returns the encoded length.
fn encode_business(value: u64, out: &mut [u8]) -> usize {
    const PREFIX: &[u8] = b"{\"output\":{\"value\":";
    const SUFFIX: &[u8] = b"},\"status\":\"ok\",\"usage\":null}";
    let mut len = 0;
    let mut index = 0;
    while index < PREFIX.len() {
        out[len] = PREFIX[index];
        len += 1;
        index += 1;
    }
    let mut digits = [0u8; 20];
    let mut count = 0;
    let mut rest = value;
    loop {
        digits[count] = b'0' + (rest % 10) as u8;
        count += 1;
        rest /= 10;
        if rest == 0 {
            break;
        }
    }
    while count > 0 {
        count -= 1;
        out[len] = digits[count];
        len += 1;
    }
    index = 0;
    while index < SUFFIX.len() {
        out[len] = SUFFIX[index];
        len += 1;
        index += 1;
    }
    len
}

// ---------------------------------------------------------------------------
// Response encoding
// ---------------------------------------------------------------------------

fn encode_error(writer: &mut Writer<'_>, code: &[u8], detail: &[u8], disposition: &[u8]) {
    // Canonical key order for a 3-entry map: v(1), error(5), disposition(11).
    writer.byte(0xa3);
    writer.text(b"v");
    writer.uint(1);
    writer.text(b"error");
    writer.byte(0xa2);
    writer.text(b"code");
    writer.text(code);
    writer.text(b"detail");
    writer.text(detail);
    writer.text(b"disposition");
    writer.text(disposition);
}

fn encode_response(parsed: Parsed, out: &mut [u8]) -> usize {
    let mut writer = Writer::new(out);
    match parsed {
        Parsed::Invoke(value) => {
            let mut business = [0u8; BUSINESS_CAP];
            let business_len = encode_business(value, &mut business);
            // Canonical key order: v(1), output(6), disposition(11).
            writer.byte(0xa3);
            writer.text(b"v");
            writer.uint(1);
            writer.text(b"output");
            writer.bstr(&business[..business_len]);
            writer.text(b"disposition");
            writer.text(b"ok");
        }
        Parsed::Unknown => {
            encode_error(
                &mut writer,
                b"outcome_unknown",
                b"guest step outcome could not be determined",
                b"unknown",
            );
        }
        Parsed::Trap | Parsed::Denied => {
            core::arch::wasm32::unreachable();
        }
        Parsed::Refused => {
            encode_error(
                &mut writer,
                b"unsupported_operation",
                b"operation is not supported by the G6 baseline guest",
                b"refused",
            );
        }
        Parsed::Fault(fault) => {
            encode_error(&mut writer, b"invalid_input", fault.detail(), b"error");
        }
    }
    writer.len
}

// ---------------------------------------------------------------------------
// Canonical ABI surface
// ---------------------------------------------------------------------------

unsafe fn heap_base() -> *mut u8 {
    core::ptr::addr_of_mut!(HEAP) as *mut u8
}

/// Canonical-ABI allocator for `list<u8>` lowering/lifting. Bump-only with a
/// hard cap; `old_ptr`/`old_len` are intentionally ignored because the guest
/// never reuses freed allocations.
#[no_mangle]
pub unsafe extern "C" fn cabi_realloc(
    old_ptr: *mut u8,
    old_len: usize,
    align: usize,
    new_len: usize,
) -> *mut u8 {
    let _ = (old_ptr, old_len);
    let align = if align == 0 { 1 } else { align };
    let used = core::ptr::read_volatile(core::ptr::addr_of!(HEAP_USED));
    let aligned = match used.checked_add(align - 1) {
        Some(value) => value & !(align - 1),
        None => core::arch::wasm32::unreachable(),
    };
    if new_len > HEAP_CAP || aligned > HEAP_CAP - new_len {
        core::arch::wasm32::unreachable();
    }
    core::ptr::write_volatile(core::ptr::addr_of_mut!(HEAP_USED), aligned + new_len);
    heap_base().add(aligned)
}

/// Frozen guest entry point. Receives the complete canonical
/// `v29-harness-envelope-v1` request and returns a pointer to the canonical-ABI
/// result tuple `(discriminant, payload_ptr, payload_len)`.
unsafe fn reply_err(message: &[u8]) -> u32 {
    let out = cabi_realloc(core::ptr::null_mut(), 0, 1, message.len());
    let mut index = 0;
    while index < message.len() {
        core::ptr::write_volatile(out.add(index), message[index]);
        index += 1;
    }
    let result = core::ptr::addr_of_mut!(RESULT) as *mut u32;
    core::ptr::write_volatile(result, 1);
    core::ptr::write_volatile(result.add(1), out as u32);
    core::ptr::write_volatile(result.add(2), message.len() as u32);
    result as u32
}

#[no_mangle]
pub unsafe extern "C" fn step(in_ptr: u32, in_len: u32) -> u32 {
    let input: &[u8] = if in_len == 0 {
        &[]
    } else {
        core::slice::from_raw_parts(in_ptr as *const u8, in_len as usize)
    };
    let parsed = parse_request(input);
    // Every byte of the request has been consumed above; no reference into the
    // caller's buffer survives. Reclaiming the bump heap keeps a repeated call
    // on one instance inside a bounded footprint.
    core::ptr::write_volatile(core::ptr::addr_of_mut!(HEAP_USED), 0);
    match parsed {
        Parsed::Trap => core::arch::wasm32::unreachable(),
        Parsed::Denied => return reply_err(b"guest step denied"),
        _ => {}
    }
    let mut buffer = [0u8; RESPONSE_CAP];
    let len = encode_response(parsed, &mut buffer);
    let out = cabi_realloc(core::ptr::null_mut(), 0, 1, len);
    let mut index = 0;
    while index < len {
        core::ptr::write_volatile(out.add(index), buffer[index]);
        index += 1;
    }
    let result = core::ptr::addr_of_mut!(RESULT) as *mut u32;
    core::ptr::write_volatile(result, 0);
    core::ptr::write_volatile(result.add(1), out as u32);
    core::ptr::write_volatile(result.add(2), len as u32);
    result as u32
}
