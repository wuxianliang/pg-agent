;; Z1a handwritten canonical-ABI probe core module (spike evidence only).
;; Uses the standard32/cm32p2 names emitted by wasm-tools 1.263.0 --dummy.
;; The binary report returned for non-empty input is:
;;   offset 0..4   ASCII "Z1AH"
;;   offset 4..8   observed step input pointer (little-endian u32)
;;   offset 8..12  observed step input length
;;   offset 12..16 first host-driven realloc call count marker
;;   offset 16..20 first realloc alignment
;;   offset 20..24 first realloc new_len
;;   offset 24..28 first realloc result pointer
;;   offset 28..32 callee-allocated return-record pointer
;;   offset 32..   exact echo of input bytes

(module
  (memory (export "cm32p2_memory") 1)
  (global $arena_off (mut i32) (i32.const 128))

  (func $alloc (param $len i32) (param $align i32) (result i32)
    (local $cur i32)
    (local $base i32)
    (local.set $cur (global.get $arena_off))
    (local.set $base
      (i32.and
        (i32.add (local.get $cur) (i32.sub (local.get $align) (i32.const 1)))
        (i32.xor (i32.sub (local.get $align) (i32.const 1)) (i32.const -1))))
    (if (i32.gt_u (i32.add (local.get $base) (local.get $len)) (i32.const 65536))
      (then (unreachable)))
    (global.set $arena_off (i32.add (local.get $base) (local.get $len)))
    (local.get $base))

  (func $copy (param $dst i32) (param $src i32) (param $len i32)
    (local $i i32)
    (block $done
      (loop $loop
        (br_if $done (i32.ge_u (local.get $i) (local.get $len)))
        (i32.store8 (i32.add (local.get $dst) (local.get $i))
                    (i32.load8_u (i32.add (local.get $src) (local.get $i))))
        (local.set $i (i32.add (local.get $i) (i32.const 1)))
        (br $loop))))

  (func (export "cm32p2_realloc")
        (param $old_ptr i32) (param $old_len i32) (param $align i32) (param $new_len i32)
        (result i32)
    (local $ptr i32)
    (if (result i32) (i32.eqz (local.get $new_len))
      (then (i32.const 0))
      (else
        (local.set $ptr (call $alloc (local.get $new_len) (local.get $align)))
        (call $copy (local.get $ptr) (local.get $old_ptr)
          (select (local.get $old_len) (local.get $new_len)
            (i32.lt_u (local.get $old_len) (local.get $new_len))))
        ;; Count every call to the exported canonical realloc entry.  Parameter
        ;; capture is limited to the first call so the report also exposes the
        ;; initial host-lowering shape without a variable-length log format.
        (if (i32.eqz (i32.load (i32.const 0)))
          (then
            (i32.store (i32.const 4) (local.get $old_ptr))
            (i32.store (i32.const 8) (local.get $old_len))
            (i32.store (i32.const 12) (local.get $align))
            (i32.store (i32.const 16) (local.get $new_len))
            (i32.store (i32.const 20) (local.get $ptr))))
        (i32.store (i32.const 0) (i32.add (i32.load (i32.const 0)) (i32.const 1)))
        (local.get $ptr))))

  (func (export "cm32p2||step") (param $in_ptr i32) (param $in_len i32) (result i32)
    (local $ret i32)
    (local $out i32)
    (local $out_len i32)
    (i32.store (i32.const 24) (local.get $in_ptr))
    (i32.store (i32.const 28) (local.get $in_len))
    (local.set $ret (call $alloc (i32.const 12) (i32.const 4)))
    (if (i32.eqz (local.get $in_len))
      (then
        ;; result err: u8 discriminant 1 plus zero padding, then UTF-8 ptr/len.
        ;; Storing i32 little-endian writes the discriminant and zero padding in one operation.
        (i32.store (local.get $ret) (i32.const 1))
        (i32.store (i32.add (local.get $ret) (i32.const 4)) (i32.const 64))
        (i32.store (i32.add (local.get $ret) (i32.const 8)) (i32.const 11))
        (return (local.get $ret))))
    (local.set $out_len (i32.add (local.get $in_len) (i32.const 32)))
    (local.set $out (call $alloc (local.get $out_len) (i32.const 1)))
    (i32.store (local.get $out) (i32.const 0x4841315a))
    (i32.store (i32.add (local.get $out) (i32.const 4)) (i32.load (i32.const 24)))
    (i32.store (i32.add (local.get $out) (i32.const 8)) (i32.load (i32.const 28)))
    (i32.store (i32.add (local.get $out) (i32.const 12)) (i32.load (i32.const 0)))
    (i32.store (i32.add (local.get $out) (i32.const 16)) (i32.load (i32.const 12)))
    (i32.store (i32.add (local.get $out) (i32.const 20)) (i32.load (i32.const 16)))
    (i32.store (i32.add (local.get $out) (i32.const 24)) (i32.load (i32.const 20)))
    (i32.store (i32.add (local.get $out) (i32.const 28)) (local.get $ret))
    (call $copy (i32.add (local.get $out) (i32.const 32)) (local.get $in_ptr) (local.get $in_len))
    ;; result ok: u8 discriminant 0 plus zero padding, then list ptr/len.
    (i32.store (local.get $ret) (i32.const 0))
    (i32.store (i32.add (local.get $ret) (i32.const 4)) (local.get $out))
    (i32.store (i32.add (local.get $ret) (i32.const 8)) (local.get $out_len))
    (local.get $ret))

  ;; The probe uses a fresh instance for every call; post-return therefore has
  ;; no guest-owned reuse cleanup to perform. This is spike glue, not production allocation policy.
  (func (export "cm32p2||step_post") (param i32))
  (func (export "cm32p2_initialize"))
  (data (i32.const 64) "empty input")
)
