// User implementation for world fiber
// Generated canonical ABI glue remains in bindings.mbt.

///|
/// preflight-step-v1: return the exact input bytes followed by ":g6".
pub fn step(input : Array[Byte]) -> Result[Array[Byte], String] {
  let output = Array::new(capacity=input.length() + 3)
  for byte in input {
    output.push(byte)
  }
  output.push(b':')
  output.push(b'g')
  output.push(b'6')
  Ok(output)
}

///| Canonical ABI post-return: release every ABI buffer allocated for this call.
#export_name("cabi_post_step")
pub fn cabi_post_step(retptr : Int) -> Unit {
  ignore(retptr)
  @cabi.cabi_reset()
}
