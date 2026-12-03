// 临时 C 替身, 占位 swift_core_transform —— 仅用于 ABI 验证, 随后替换为真 Swift object
typedef unsigned char u8;
int swift_core_transform(const u8 *in_ptr, int in_len, u8 *out_ptr, int out_cap) {
  if (in_len > out_cap) return -1;
  for (int i = 0; i < in_len; i++) out_ptr[i] = in_ptr[i] + 1;
  return in_len;
}
