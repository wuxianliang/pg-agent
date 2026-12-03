// Embedded Swift 纯计算核: 字节 +1 变换 (spike 语义)
// ABI: int swift_core_transform(const uint8*, int32, uint8*, int32)
@_cdecl("swift_core_transform")
func swiftCoreTransform(_ inPtr: UnsafePointer<UInt8>, _ inLen: Int32,
                        _ outPtr: UnsafeMutablePointer<UInt8>, _ outCap: Int32) -> Int32 {
  if inLen > outCap { return -1 }
  for i in 0..<Int(inLen) {
    outPtr[i] = inPtr[i] &+ 1
  }
  return inLen
}
