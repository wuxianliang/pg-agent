;; v26 W3 zero-import memory-growth probe core module.
;; Spike scaffold only; not production pgwasm engine code.
;;
;; Component-level contract (w3-memory-growth.wit):
;;   step: func(input: list<u8>) -> list<u8>
;; Input contract:
;;   exactly 4 bytes, little-endian u32 delta_pages, with 0 <= delta_pages <= 16.
;; Behavior:
;;   performs one memory.grow(delta_pages) request. If the request fails, the
;;   guest traps. On success output is exactly 8 bytes:
;;     bytes 0..3: previous memory size in pages, u32le
;;     bytes 4..7: new memory size in pages, u32le
;; The small input range is deliberate: budget tests can exceed low resource
;; caps without allocating large amounts of memory in a scratch backend.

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
    (local $delta_pages i32)
    (local $old_pages i32)
    (local $new_pages i32)
    (local $ret i32)
    (local $out i32)
    (if (i32.ne (local.get $in_len) (i32.const 4))
      (then (unreachable)))
    (local.set $delta_pages (i32.load (local.get $in_ptr)))
    (if (i32.gt_u (local.get $delta_pages) (i32.const 16))
      (then (unreachable)))

    ;; This is the resource-growth hit point. A ResourceLimiter may reject the
    ;; request before the guest observes memory.grow's -1 result; either way the
    ;; probe does not convert the failure into a business return.
    (local.set $old_pages (memory.grow (local.get $delta_pages)))
    (if (i32.eq (local.get $old_pages) (i32.const -1))
      (then (unreachable)))
    (local.set $new_pages (memory.size))

    (local.set $ret (call $alloc (i32.const 8) (i32.const 4)))
    (local.set $out (call $alloc (i32.const 8) (i32.const 1)))
    (i32.store (local.get $out) (local.get $old_pages))
    (i32.store (i32.add (local.get $out) (i32.const 4)) (local.get $new_pages))
    (i32.store (local.get $ret) (local.get $out))
    (i32.store (i32.add (local.get $ret) (i32.const 4)) (i32.const 8))
    (local.get $ret))

  (func (export "cm32p2||step_post") (param i32))
  (func (export "cm32p2_initialize"))
)
