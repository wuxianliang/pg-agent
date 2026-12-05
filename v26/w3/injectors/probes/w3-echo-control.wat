;; v26 W3 zero-import success/echo control probe core module.
;; Spike scaffold only; not production pgwasm engine code.
;;
;; Component-level contract (w3-echo-control.wit):
;;   step: func(input: list<u8>) -> list<u8>
;; Byte-level behavior:
;;   output bytes are exactly the input bytes.
;;
;; The canonical-ABI export names are the modern cm32p2 names accepted by
;; wasm-tools 1.263.0. This file is self-contained and does not import W2/Z code.

(module
  (memory (export "cm32p2_memory") 1)
  (global $arena_off (mut i32) (i32.const 128))

  (func $ensure_memory (param $end i32)
    (local $needed_pages i32)
    (local $current_pages i32)
    (local.set $needed_pages
      (i32.div_u (i32.add (local.get $end) (i32.const 65535)) (i32.const 65536)))
    (local.set $current_pages (memory.size))
    (if (i32.gt_u (local.get $needed_pages) (local.get $current_pages))
      (then
        (if (i32.eqz
              (i32.ne
                (memory.grow (i32.sub (local.get $needed_pages) (local.get $current_pages)))
                (i32.const -1)))
          (then (unreachable))))))

  (func $alloc (param $len i32) (param $align i32) (result i32)
    (local $cur i32)
    (local $base i32)
    (local.set $cur (global.get $arena_off))
    (local.set $base
      (i32.and
        (i32.add (local.get $cur) (i32.sub (local.get $align) (i32.const 1)))
        (i32.xor (i32.sub (local.get $align) (i32.const 1)) (i32.const -1))))
    (call $ensure_memory (i32.add (local.get $base) (local.get $len)))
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
        (local.get $ptr))))

  (func (export "cm32p2||step") (param $in_ptr i32) (param $in_len i32) (result i32)
    (local $ret i32)
    (local $out i32)
    (local.set $ret (call $alloc (i32.const 8) (i32.const 4)))
    (local.set $out (call $alloc (local.get $in_len) (i32.const 1)))
    (call $copy (local.get $out) (local.get $in_ptr) (local.get $in_len))
    ;; A list<u8> return flattens to two words, so the lifted core function
    ;; returns a pointer to the (ptr,len) pair.
    (i32.store (local.get $ret) (local.get $out))
    (i32.store (i32.add (local.get $ret) (i32.const 4)) (local.get $in_len))
    (local.get $ret))

  ;; Fresh Store/Instance execution means post-return has no guest-owned reuse
  ;; cleanup to perform. This is spike glue, not production allocation policy.
  (func (export "cm32p2||step_post") (param i32))
  (func (export "cm32p2_initialize"))
)
