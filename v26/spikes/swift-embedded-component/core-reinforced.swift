// 加固测试: 真实 repoprompt 式计算 —— Array 分配 + 泛型 + 闭包 + String 构造
// 语义: 输入视为行序列, 输出每行长度的变体编码统计 (codemap-ish 聚合)
@_cdecl("swift_core_transform")
func swiftCoreTransform(_ inPtr: UnsafePointer<UInt8>, _ inLen: Int32,
                        _ outPtr: UnsafeMutablePointer<UInt8>, _ outCap: Int32) -> Int32 {
  let n = Int(inLen)
  // Array 堆分配 —— 测试 embedded runtime malloc 链
  var bytes = [UInt8](repeating: 0, count: n)
  for i in 0..<n { bytes[i] = inPtr[i] }

  // 泛型 + 闭包 + 高阶函数
  let lineLengths = bytes.split(separator: 10).map { $0.count }
  let total = lineLengths.reduce(0, +)
  let lines = lineLengths.count

  // 输出: [lines u32le][total u32le][max u32le][+1 变换的前 N 字节]
  let maxLine = lineLengths.max() ?? 0
  var out = [UInt8]()
  out.reserveCapacity(12 + n)
  func appendU32(_ v: Int) {
    out.append(UInt8(v & 0xff)); out.append(UInt8((v >> 8) & 0xff))
    out.append(UInt8((v >> 16) & 0xff)); out.append(UInt8((v >> 24) & 0xff))
  }
  appendU32(lines); appendU32(total); appendU32(maxLine)
  let budget = min(n, Int(outCap) - 12)
  for i in 0..<budget { out.append(bytes[i] &+ 1) }

  if out.count > Int(outCap) { return -1 }
  for i in 0..<out.count { outPtr[i] = out[i] }
  return Int32(out.count)
}
