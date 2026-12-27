/// V29 G5H-R1-FIX-02 cross-language dispatch fixture (test-only), MoonBit.
///
/// This file replaces `impl/impl.mbt` of the committed H5c guest template
/// (`v29/wasm/languages/moonbit/guest`). Everything else — `moon.mod`,
/// `impl/bindings.mbt`, `impl/moon.pkg` and the patched canonical ABI glue in
/// `gen/cabi/*` (H5b patches 0001/0002) — is staged byte-for-byte from the
/// committed tree by `v29/tests/fixtures/harness_dispatch/build.py`.
///
/// Semantic difference from the committed preflight guest (which returns
/// `input || ":g6"` and therefore can never produce a Harness response):
/// `step` returns the fixed canonical Harness-response-v1 `ok` document
///
///     {v: 1, output: <49-byte canonical S1 business JSON>, disposition: "ok"}
///
/// with `output = {"output":{"value":1},"status":"ok","usage":null}`, so the
/// Host business decoder accepts it unchanged and the lane is a real
/// `succeeded` dispatch.
///
/// The response bytes are the same 77 bytes used by the committed C17 and Rust
/// fixtures; the fixture gate compares the business-output digest across all
/// three languages.

/// Canonical CBOR `{v: 1, output: BUSINESS, disposition: "ok"}` (77 bytes).
fn response_bytes() -> Array[Int] {
  [
  0xA3, 0x61, 0x76, 0x01, 0x66, 0x6F, 0x75, 0x74, 0x70, 0x75, 0x74, 0x58, 0x31,
  0x7B, 0x22, 0x6F, 0x75, 0x74, 0x70, 0x75, 0x74, 0x22, 0x3A, 0x7B, 0x22, 0x76,
  0x61, 0x6C, 0x75, 0x65, 0x22, 0x3A, 0x31, 0x7D, 0x2C, 0x22, 0x73, 0x74, 0x61,
  0x74, 0x75, 0x73, 0x22, 0x3A, 0x22, 0x6F, 0x6B, 0x22, 0x2C, 0x22, 0x75, 0x73,
  0x61, 0x67, 0x65, 0x22, 0x3A, 0x6E, 0x75, 0x6C, 0x6C, 0x7D, 0x6B, 0x64, 0x69,
  0x73, 0x70, 0x6F, 0x73, 0x69, 0x74, 0x69, 0x6F, 0x6E, 0x62, 0x6F, 0x6B,
  ]
}

///|
/// R1-FIX-02 fixture step: ignore the input, return the fixed ok response.
pub fn step(input : Array[Byte]) -> Result[Array[Byte], String] {
  ignore(input)
  let bytes = response_bytes()
  let output : Array[Byte] = Array::new(capacity=bytes.length())
  for value in bytes {
    output.push(value.to_byte())
  }
  Ok(output)
}

///| Canonical ABI post-return: release every ABI buffer allocated for this call.
#export_name("cabi_post_step")
pub fn cabi_post_step(retptr : Int) -> Unit {
  ignore(retptr)
  @cabi.cabi_reset()
}
